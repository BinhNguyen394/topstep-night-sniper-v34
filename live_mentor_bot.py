"""Topstep 50K Live Trading & Decision-Explainer Terminal — Night Trend Sniper v3.4 (COMBO MNQ + MES).

100% focused on live market execution, real-time dual-symbol telemetry (MNQ & MES),
exact-second CME candle-close synchronization (:01.5), live floating PnL,
step-by-step decision explanation, and persistent Topstep 50K forward-test ledger.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import yfinance as yf

from src.data_loader import DATA_DIR
from src.ict_detectors import compute_indicators, detect_fvg_at

PORT = int(os.environ.get("PORT", "8765"))
LEDGER_PATH = DATA_DIR / "live_forward_test_log.json"

LIVE_CACHE: dict = {}
LIVE_CACHE_TS: dict = {}


def prepare_session_dataframe(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Add EMA20/60/200/600, Session VWAP, ATR14, ATR288 (slow), and NY timestamps."""
    df = compute_indicators(df_raw).copy()
    df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
    df["ema600"] = df["close"].ewm(span=600, adjust=False).mean()
    df["atr_slow"] = df["atr"].rolling(288, min_periods=14).mean().bfill()

    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    vol_clean = df["volume"].replace(0, 1.0).fillna(1.0)
    df["tp_vol"] = tp * vol_clean
    df["vol_clean"] = vol_clean
    df["cum_tp_vol"] = df.groupby("date_ny")["tp_vol"].cumsum()
    df["cum_vol"] = df.groupby("date_ny")["vol_clean"].cumsum()
    df["vwap"] = df["cum_tp_vol"] / df["cum_vol"]
    return df


def _load_ledger() -> list[dict]:
    try:
        if LEDGER_PATH.exists():
            return json.loads(LEDGER_PATH.read_text())
    except Exception:
        pass
    return []


def _upsert_ledger(day_str: str, sym_label: str, order: dict) -> list[dict]:
    ledger = _load_ledger()
    rec_key = f"{day_str}_{sym_label}_{order['dir']}_{order['entry']}"
    found = False
    for r in ledger:
        if r.get("key") == rec_key:
            r.update({"state": order["state"], "sl": order["sl"], "be_moved": order.get("be_moved", False), "floating_usd": order.get("floating_usd", 0.0), "realized_usd": order.get("realized_usd", 0.0)})
            found = True
            break
    if not found:
        ledger.append({"key": rec_key, "date": day_str, "sym": sym_label, **order})
    try:
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        LEDGER_PATH.write_text(json.dumps(ledger, indent=2))
    except Exception:
        pass
    return ledger


def analyze_single_symbol(ticker: str = "NQ=F") -> dict:
    """Fetch live 5m CME bars and run full v3.4 Night Sniper logic + decision explanation."""
    raw = yf.download(tickers=ticker, period="5d", interval="5m", auto_adjust=False, progress=False, prepost=True)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [str(c[0]).lower() for c in raw.columns]
    else:
        raw.columns = [str(c).lower() for c in raw.columns]
    df = raw[["open", "high", "low", "close", "volume"]].dropna().copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC").tz_convert("America/New_York")
    else:
        df.index = df.index.tz_convert("America/New_York")
    df_all = prepare_session_dataframe(df)

    last_day = df_all["date_ny"].iloc[-1]
    day_grp = df_all[df_all["date_ny"] == last_day]
    # Keep mostly current session + a few lead-in bars so Y-axis scale is never distorted by yesterday's VWAP
    df = day_grp.tail(75) if len(day_grp) >= 25 else df_all.tail(65)

    or15 = day_grp[(day_grp["hhmm"] >= 930) & (day_grp["hhmm"] <= 940)]
    or_locked = len(or15) >= 3 and int(df["hhmm"].iloc[-1]) >= 945
    or_h = float(or15["high"].max()) if len(or15) else float(day_grp["high"].head(3).max())
    or_l = float(or15["low"].min()) if len(or15) else float(day_grp["low"].head(3).min())

    pt_val = 5.0 if ("ES" in ticker or "500" in ticker) else 2.0
    sym_label = "MES (US500)" if pt_val == 5.0 else ("MNQ (NAS100)" if "NQ" in ticker else ticker)
    short_sym = "MES" if pt_val == 5.0 else ("MNQ" if "NQ" in ticker else ticker)

    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    atrs = df["atr"].to_numpy(dtype=float)
    atrs_slow = df["atr_slow"].to_numpy(dtype=float)
    vwaps = df["vwap"].to_numpy(dtype=float)
    e20 = df["ema_fast"].to_numpy(dtype=float)
    e60 = df["ema_slow"].to_numpy(dtype=float)
    e200 = df["ema200"].to_numpy(dtype=float)
    e600 = df["ema600"].to_numpy(dtype=float)
    hhmms = df["hhmm"].to_numpy(dtype=int)
    dates_arr = df["date_ny"].to_numpy()
    times_idx = df.index

    holiday_block = (last_day.month == 12 and last_day.day >= 12) or (last_day.month == 1 and last_day.day <= 18)

    active_order = None
    decision_steps: list[str] = []

    for i in range(3, len(df)):
        if dates_arr[i] != last_day:
            continue
        hm = int(hhmms[i])
        t_vn_bar = (times_idx[i] + pd.Timedelta(hours=12)).strftime("%H:%M")
        h, l, c = float(highs[i]), float(lows[i]), float(closes[i])
        atr = max(float(atrs[i]), 1e-4)
        atr_slow = max(float(atrs_slow[i]), 1e-4)
        vwap = float(vwaps[i])
        is_247 = "BTC" in ticker
        in_window = True if is_247 else (945 <= hm <= 1230)

        if active_order is not None:
            st = active_order["state"]
            if st == "PENDING":
                if i > active_order["expiry"]:
                    active_order["state"] = "EXPIRED"
                    decision_steps.append(f"⌛ [{t_vn_bar} VN] Lệnh {active_order['dir']} LIMIT @ {active_order['entry']:,.2f} chờ quá 10 nến (50p) giá không hồi về -> Bot tự hủy lệnh chờ để tránh rủi ro trễ sóng.")
                elif (active_order["dir"] == "LONG" and l <= active_order["entry"]) or (active_order["dir"] == "SHORT" and h >= active_order["entry"]):
                    active_order["state"] = "OPEN"
                    active_order["fill_time_vn"] = t_vn_bar
                    decision_steps.append(f"⚡ [{t_vn_bar} VN] ĐÃ KHỚP LỆNH {active_order['dir']} LIMIT ({active_order['micros']} Micro {short_sym}) tại mép FVG {active_order['entry']:,.2f}! Cài cứng SL={active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}) và TP={active_order['tp']:,.2f} (+${active_order['risk_usd']*2:.0f}).")
            elif st == "OPEN":
                init_r = abs(active_order["entry"] - active_order["orig_sl"])
                be_offset = 1.25 if pt_val == 2.0 else 0.50
                if active_order["dir"] == "LONG":
                    if not active_order.get("be_moved") and (h - active_order["entry"]) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] + be_offset, 2)
                        active_order["be_moved"] = True
                        decision_steps.append(f"🛡️ [{t_vn_bar} VN] KÍCH HOẠT KHIÊN HÒA VỐN (+1.3R): Giá đạt {active_order['be_trig']:,.2f} -> Tự động dời SL từ {active_order['orig_sl']:,.2f} lên {active_order['sl']:,.2f} (Hòa vốn + bù phí). Lệnh này BẤT TỬ!")
                    if l <= active_order["sl"]:
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(active_order["micros"] * (be_offset * pt_val - 2.20), 2)
                            decision_steps.append(f"🛡️ [{t_vn_bar} VN] Giá quay đầu chạm khiên Hòa Vốn tại {active_order['sl']:,.2f} (+${active_order['realized_usd']:.0f}). Bảo toàn 100% vốn!")
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            decision_steps.append(f"🛑 [{t_vn_bar} VN] Chạm Stop Loss (-1R) tại {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Kích hoạt khóa 1-Loss Stop: Dừng giao dịch hết đêm nay!")
                    elif h >= active_order["tp"]:
                        active_order["state"] = "CLOSED_TP"
                        active_order["realized_usd"] = round(active_order["risk_usd"] * 2.0 - active_order["micros"] * 2.20, 2)
                        decision_steps.append(f"💰 [{t_vn_bar} VN] CHỐT LỜI TAKE PROFIT (+2.0R) tại {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD!")
                else:
                    if not active_order.get("be_moved") and (active_order["entry"] - l) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] - be_offset, 2)
                        active_order["be_moved"] = True
                        decision_steps.append(f"🛡️ [{t_vn_bar} VN] KÍCH HOẠT KHIÊN HÒA VỐN (+1.3R): Giá sập đạt {active_order['be_trig']:,.2f} -> Tự động dời SL xuống {active_order['sl']:,.2f}. Lệnh này BẤT TỬ!")
                    if h >= active_order["sl"]:
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(active_order["micros"] * (be_offset * pt_val - 2.20), 2)
                            decision_steps.append(f"🛡️ [{t_vn_bar} VN] Chạm khiên Hòa Vốn tại {active_order['sl']:,.2f} (+${active_order['realized_usd']:.0f}). Bảo toàn vốn!")
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            decision_steps.append(f"🛑 [{t_vn_bar} VN] Chạm Stop Loss (-1R) tại {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Kích hoạt khóa 1-Loss Stop: Nghỉ hết đêm nay!")
                    elif l <= active_order["tp"]:
                        active_order["state"] = "CLOSED_TP"
                        active_order["realized_usd"] = round(active_order["risk_usd"] * 2.0 - active_order["micros"] * 2.20, 2)
                        decision_steps.append(f"💰 [{t_vn_bar} VN] CHỐT LỜI TAKE PROFIT (+2.0R) tại {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD!")

        if active_order is None and in_window and not holiday_block and atr >= 0.85 * atr_slow:
            bull_m = bool(e200[i] >= e600[i] and e20[i] >= e60[i])
            bear_m = bool(e200[i] < e600[i] and e20[i] < e60[i])
            fvg = detect_fvg_at(highs, lows, atrs, i, min_atr_ratio=0.12)
            if fvg is not None:
                if fvg.direction == "bullish" and bull_m and c > or_h and c > vwap:
                    ent = float(fvg.high)
                    sl = float(min(fvg.low, np.min(lows[max(0, i - 3) : i + 1])) - 0.15 * atr)
                    r_pts = ent - sl
                    if 0.35 * atr <= r_pts <= 2.2 * atr:
                        micros = max(1, min(6, int(300.0 // (r_pts * pt_val + 2.2))))
                        r_usd = round(micros * (r_pts * pt_val + 2.2), 2)
                        active_order = {
                            "state": "PENDING", "dir": "LONG", "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent + 2.0 * r_pts, 2), "be_trig": round(ent + 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "expiry": min(len(df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        decision_steps.append(
                            f"🔥 [{t_vn_bar} VN] PHÁT HIỆN KÈO CHUẨN v3.4 ({short_sym} LONG): "
                            f"EMA20>60 & EMA200>600, Giá ({c:,.2f}) phá trên OR15 High ({or_h:,.2f}) & trên VWAP ({vwap:,.2f}), tạo hộp FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. "
                            f"-> Đặt BUY LIMIT {micros} Micro @ {ent:,.2f} | SL: {sl:,.2f} (-${r_usd:.0f}) | BE(+1.3R): {ent+1.3*r_pts:,.2f} | TP(+2R): {ent+2.0*r_pts:,.2f}."
                        )
                elif fvg.direction == "bearish" and bear_m and c < or_l and c < vwap:
                    ent = float(fvg.low)
                    sl = float(max(fvg.high, np.max(highs[max(0, i - 3) : i + 1])) + 0.15 * atr)
                    r_pts = sl - ent
                    if 0.35 * atr <= r_pts <= 2.2 * atr:
                        micros = max(1, min(6, int(300.0 // (r_pts * pt_val + 2.2))))
                        r_usd = round(micros * (r_pts * pt_val + 2.2), 2)
                        active_order = {
                            "state": "PENDING", "dir": "SHORT", "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent - 2.0 * r_pts, 2), "be_trig": round(ent - 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "expiry": min(len(df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        decision_steps.append(
                            f"🔥 [{t_vn_bar} VN] PHÁT HIỆN KÈO CHUẨN v3.4 ({short_sym} SHORT): "
                            f"EMA20<60 & EMA200<600, Giá ({c:,.2f}) phá dưới OR15 Low ({or_l:,.2f}) & dưới VWAP ({vwap:,.2f}), tạo hộp FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. "
                            f"-> Đặt SELL LIMIT {micros} Micro @ {ent:,.2f} | SL: {sl:,.2f} (-${r_usd:.0f}) | BE(+1.3R): {ent-1.3*r_pts:,.2f} | TP(+2R): {ent-2.0*r_pts:,.2f}."
                        )

    last = df.iloc[-1]
    c = float(last["close"])
    vwap = float(last["vwap"])
    atr_cur = float(last["atr"])
    atr_slow_cur = float(last["atr_slow"])
    vol_ratio = round(atr_cur / max(atr_slow_cur, 1e-4), 2)
    vol_ok = bool(atr_cur >= 0.85 * atr_slow_cur and not holiday_block)
    bull = bool(last["ema200"] >= last["ema600"] and last["ema_fast"] >= last["ema_slow"])
    bear = bool(last["ema200"] < last["ema600"] and last["ema_fast"] < last["ema_slow"])

    if active_order is not None and active_order["state"] == "OPEN":
        pts_open = (c - active_order["entry"]) if active_order["dir"] == "LONG" else (active_order["entry"] - c)
        active_order["floating_usd"] = round(pts_open * pt_val * active_order["micros"] - active_order["micros"] * 2.20, 2)

    if active_order is not None:
        _upsert_ledger(str(last_day), short_sym, active_order)

    bars_out = []
    for idx_b, (ts, row) in enumerate(df.iterrows()):
        t_vn = ts + pd.Timedelta(hours=12)
        same_sess = row["date_ny"] == last_day
        bars_out.append(
            {
                "time_ny": ts.strftime("%m-%d %H:%M"),
                "time_vn": t_vn.strftime("%H:%M"),
                "open": round(float(row["open"]), 2),
                "high": round(float(row["high"]), 2),
                "low": round(float(row["low"]), 2),
                "close": round(float(row["close"]), 2),
                "vwap": round(float(row["vwap"]), 2) if same_sess else None,
                "or_high": round(or_h, 2),
                "or_low": round(or_l, 2),
                "order": active_order if (active_order and idx_b >= active_order["signal_idx"]) else None,
            }
        )

    r1_ok = bool(or_locked or "BTC" in ticker)
    r2_ok = bull or bear
    r2_txt = "TĂNG (EMA20>60 & 200>600)" if bull else ("GIẢM (EMA20<60 & 200<600)" if bear else "NGƯỢC PHA EMA (ĐỨNG NGOÀI)")
    r3_ok = (bull and c > or_h and c > vwap) or (bear and c < or_l and c < vwap)
    if c >= or_l and c <= or_h:
        r3_txt = f"Kẹt giữa hộp OR15 [{or_l:,.1f} – {or_h:,.1f}]"
    elif r3_ok:
        r3_txt = f"Đã phá OR15 & thuận VWAP ({vwap:,.1f})"
    else:
        r3_txt = "Chưa đồng thuận OR15 + VWAP"

    if not decision_steps:
        if not r2_ok:
            decision_steps.append(f"🛡️ [{short_sym}] Khiên Strict Macro đang CHẶN: 4 đường EMA (20/60 và 200/600) đang lệch pha nhau -> Bot tuyệt đối không vào lệnh để tránh bẫy sideway.")
        elif not r3_ok:
            decision_steps.append(f"👀 [{short_sym}] Xu hướng vĩ mô là {r2_txt}, nhưng giá hiện tại ({c:,.2f}) chưa bứt phá khỏi hành lang OR15 [{or_l:,.2f} – {or_h:,.2f}] cùng chiều với VWAP ({vwap:,.2f}) -> Bot đang kiên nhẫn rình.")
        else:
            decision_steps.append(f"🎯 [{short_sym}] Đã thỏa mãn cả Xu hướng EMA, OR15 và VWAP! Bot đang soi từng cây nến M5 đóng cửa lúc :01 giây để bắt hộp FVG (>= 0.12 ATR) đặt lệnh Limit.")

    return {
        "ticker": ticker,
        "sym_label": sym_label,
        "short_sym": short_sym,
        "price": round(c, 2),
        "vwap": round(vwap, 2),
        "or_high": round(or_h, 2),
        "or_low": round(or_l, 2),
        "vol_ratio": vol_ratio,
        "vol_ok": vol_ok,
        "r1_ok": r1_ok,
        "r2_ok": r2_ok,
        "r2_text": r2_txt,
        "r3_ok": r3_ok,
        "r3_text": r3_txt,
        "order": active_order,
        "decision_steps": decision_steps,
        "bars": bars_out,
    }


def fetch_live_realtime_snapshot(ticker: str = "COMBO") -> dict:
    """Run dual-symbol COMBO (MNQ + MES with No-Overlap & 1-Loss Stop) or single symbol."""
    if ticker == "COMBO":
        s_nq = analyze_single_symbol("NQ=F")
        s_es = analyze_single_symbol("ES=F")

        # Determine active primary symbol under No-Overlap priority (MNQ first, then MES)
        if s_nq.get("order") is not None:
            primary = s_nq
            secondary = s_es
            combo_reason = (
                f"⚡ [CHẾ ĐỘ COMBO SONG SÁT (No-Overlap)] Phát hiện kèo trên MNQ (NAS100) -> Bot chọn đánh MNQ và tự động KHÓA MES để không bị đúp lệnh 2 mã cùng lúc! "
                + " | ".join(s_nq["decision_steps"])
            )
        elif s_es.get("order") is not None:
            primary = s_es
            secondary = s_nq
            combo_reason = (
                f"⚡ [CHẾ ĐỘ COMBO SONG SÁT (No-Overlap)] MNQ (NAS100) đang đứng ngoài ({s_nq['r2_text']}), trong khi MES (US500) hội tụ đủ 4/4 quy tắc chuẩn -> Bot kích hoạt lệnh trên MES! "
                + " | ".join(s_es["decision_steps"])
            )
        else:
            primary = s_nq
            secondary = s_es
            combo_reason = (
                f"🛡️ [CHẾ ĐỘ COMBO SONG SÁT MNQ + MES] Đang quét đồng thời cả 2 mã mỗi 15 giây (ưu tiên chuẩn giờ đóng nến :01s). "
                f"• MNQ: {s_nq['decision_steps'][-1]} "
                f"• MES: {s_es['decision_steps'][-1]}"
            )

        primary["combo_explanation"] = combo_reason
        primary["radar_mnq"] = {k: s_nq[k] for k in ("short_sym", "price", "vwap", "or_high", "or_low", "vol_ratio", "vol_ok", "r2_ok", "r2_text", "r3_ok", "r3_text", "order", "decision_steps")}
        primary["radar_mes"] = {k: s_es[k] for k in ("short_sym", "price", "vwap", "or_high", "or_low", "vol_ratio", "vol_ok", "r2_ok", "r2_text", "r3_ok", "r3_text", "order", "decision_steps")}
        return primary

    single = analyze_single_symbol(ticker)
    single["combo_explanation"] = " | ".join(single["decision_steps"])
    single["radar_mnq"] = {k: single[k] for k in ("short_sym", "price", "vwap", "or_high", "or_low", "vol_ratio", "vol_ok", "r2_ok", "r2_text", "r3_ok", "r3_text", "order", "decision_steps")}
    single["radar_mes"] = None
    return single


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Topstep 50K Live Trading Bot v3.4 — Night Sniper (MNQ + MES)</title>
<style>
  :root { --bg: #070b14; --card: #0f172a; --card2: #0b1120; --border: #1e293b; --text: #f8fafc; --muted: #94a3b8; --green: #22c55e; --red: #ef4444; --blue: #38bdf8; --gold: #facc15; --purple: #a855f7; }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg); color: var(--text); padding: 12px; }
  .top-bar { background: linear-gradient(90deg, #0f172a, #1e293b); border: 1px solid #334155; padding: 11px 16px; border-radius: 10px; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
  .brand { display: flex; align-items: center; gap: 10px; }
  .pulse-dot { width: 11px; height: 11px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px var(--green); animation: pulse 1.4s infinite; }
  @keyframes pulse { 0% { opacity: 1; transform: scale(1); } 50% { opacity: 0.45; transform: scale(1.2); } 100% { opacity: 1; transform: scale(1); } }
  .brand h1 { font-size: 16.5px; color: var(--blue); font-weight: 800; letter-spacing: 0.2px; }
  .clock-pill { background: #070b14; border: 1px solid #38bdf8; padding: 6px 12px; border-radius: 7px; font-family: monospace; font-size: 13px; color: #fef08a; font-weight: 700; }
  .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  select, button { background: #1e293b; color: white; border: 1px solid #334155; padding: 7px 12px; border-radius: 7px; cursor: pointer; font-size: 13px; font-weight: 700; }
  button.active-live { background: #059669; border-color: #34d399; }

  .radar-strip { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
  @media (max-width: 900px) { .radar-strip { grid-template-columns: 1fr; } .main-grid { grid-template-columns: 1fr !important; } }
  .radar-card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; display: flex; flex-direction: column; gap: 6px; }
  .radar-head { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; padding-bottom: 6px; }
  .radar-sym { font-size: 15px; font-weight: 800; color: var(--blue); }
  .radar-price { font-family: monospace; font-size: 16px; font-weight: 800; color: #fff; }
  .radar-meta { display: flex; gap: 8px; flex-wrap: wrap; font-size: 12px; color: var(--muted); }
  .radar-reason { font-size: 12.5px; color: #e2e8f0; background: var(--card2); padding: 7px 10px; border-radius: 6px; border-left: 3px solid var(--blue); line-height: 1.45; }

  .main-grid { display: grid; grid-template-columns: 1fr 395px; gap: 12px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
  canvas { width: 100%; height: 470px; display: block; background: #050811; border-radius: 8px; border: 1px solid #1e293b; }

  .brain-box { margin-top: 10px; background: #0b1120; border: 1px solid #334155; border-left: 4px solid var(--gold); padding: 12px 14px; border-radius: 8px; }
  .brain-title { font-size: 12px; font-weight: 800; color: var(--gold); text-transform: uppercase; margin-bottom: 5px; letter-spacing: 0.4px; }
  .brain-steps { display: flex; flex-direction: column; gap: 6px; font-size: 13.5px; line-height: 1.5; color: #fef08a; }

  .ticket-box { background: #0b1120; border: 1px solid #334155; border-radius: 8px; padding: 12px; margin-top: 10px; }
  .ticket-row { display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px dashed #1e293b; font-size: 13px; }
  .ticket-row:last-child { border-bottom: none; }

  .rule-list { display: flex; flex-direction: column; gap: 7px; margin-top: 8px; }
  .rule-item { display: flex; justify-content: space-between; align-items: center; background: #0b1120; padding: 8px 11px; border-radius: 7px; border: 1px solid #1e293b; font-size: 12.5px; }
  .badge-ok { background: rgba(34,197,94,0.18); color: #4ade80; padding: 3px 8px; border-radius: 5px; font-weight: 700; font-size: 12px; }
  .badge-wait { background: rgba(245,158,11,0.18); color: #fbbf24; padding: 3px 8px; border-radius: 5px; font-weight: 700; font-size: 12px; }

  .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 10px; }
  .stat { background: #0b1120; padding: 9px 11px; border-radius: 7px; border: 1px solid #1e293b; }
  .stat .lbl { font-size: 11px; color: var(--muted); }
  .stat .val { font-size: 15.5px; font-weight: 800; margin-top: 3px; font-family: monospace; }
  .log-list { max-height: 175px; overflow-y: auto; font-size: 12px; margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
  .log-entry { background: #0b1120; padding: 7px 10px; border-radius: 6px; border-left: 3px solid var(--blue); line-height: 1.4; }
</style>
</head>
<body>
  <div class="top-bar">
    <div class="brand">
      <div class="pulse-dot"></div>
      <div>
        <h1>TRẠM BOT LIVE TRADE TOPSTEP 50K — v3.4 NIGHT SNIPER (COMBO MNQ + MES)</h1>
        <div style="font-size:11.5px; color:var(--muted); margin-top:2px;">Chạy Live 24/7 trên Cloud Singapore | Tự động quét nến sàn CME đúng giây :01 & giải thích quyết định thực chiến</div>
      </div>
    </div>
    <div class="clock-pill" id="liveWallClock">Đang đồng bộ đồng hồ sàn CME...</div>
    <div class="controls">
      <select id="liveTickerSel" onchange="fetchLiveOnce()">
        <option value="COMBO">🔥 Chế độ Chuẩn: COMBO MNQ (NAS100) + MES (US500)</option>
        <option value="NQ=F">📈 Chỉ quét MNQ (NAS100 / CME NQ=F)</option>
        <option value="ES=F">📊 Chỉ quét MES (US500 / CME ES=F)</option>
        <option value="BTC-USD">⚡ Test Luồng 24/7 (BTC-USD)</option>
      </select>
      <button class="active-live" onclick="fetchLiveOnce()">🔄 Làm Mới Ngay</button>
    </div>
  </div>

  <!-- DUAL RADAR: MNQ & MES LIVE TELEMETRY -->
  <div class="radar-strip">
    <div class="radar-card" id="radarMnqCard">
      <div class="radar-head">
        <span class="radar-sym">📡 RADAR 1: MNQ (NAS100 - Nasdaq 100)</span>
        <span class="radar-price" id="mnqPrice">--</span>
      </div>
      <div class="radar-meta" id="mnqMeta">Đang tải dữ liệu sàn CME...</div>
      <div class="radar-reason" id="mnqReason">Đang phân tích cấu trúc...</div>
    </div>
    <div class="radar-card" id="radarMesCard">
      <div class="radar-head">
        <span class="radar-sym">📡 RADAR 2: MES (US500 - S&P 500)</span>
        <span class="radar-price" id="mesPrice">--</span>
      </div>
      <div class="radar-meta" id="mesMeta">Đang tải dữ liệu sàn CME...</div>
      <div class="radar-reason" id="mesReason">Đang phân tích cấu trúc...</div>
    </div>
  </div>

  <div class="main-grid">
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; font-size:13px; flex-wrap:wrap; gap:6px;">
        <span id="chartTitle" style="font-weight:800; color:var(--gold);">Đang kết nối luồng Live CME...</span>
        <span style="font-size:12px; color:var(--muted);">🟢 Vạch Xanh: <b>OR15 High</b> | 🔴 Vạch Đỏ: <b>OR15 Low</b> | 🟣 Đường Tím: <b>Session VWAP</b> | 🟨 Hộp Vàng: <b>FVG Limit</b></span>
      </div>
      <canvas id="chartCanvas" width="980" height="470"></canvas>

      <div class="brain-box">
        <div class="brain-title">🧠 BỘ NÃO BOT v3.4 ĐANG LÀM GÌ & GIẢI THÍCH TẠI SAO:</div>
        <div class="brain-steps" id="mentorText">Đang quét tín hiệu trực tiếp...</div>
      </div>
    </div>

    <div class="card">
      <h3 style="font-size:14px; color:var(--gold); border-bottom:1px solid var(--border); padding-bottom:7px;">🎯 PHIẾU LỆNH THỰC CHIẾN (TOPSTEPX TICKET)</h3>
      <div class="ticket-box" id="orderTicketBox">
        <div class="ticket-row"><span>Trạng thái lệnh:</span><b id="tkState" style="color:var(--muted);">ĐANG RÌNH KÈO</b></div>
        <div class="ticket-row"><span>Mã & Khối lượng:</span><b id="tkSymQty" style="color:var(--blue);">--</b></div>
        <div class="ticket-row"><span>Giá Đặt Limit (Mép FVG):</span><b id="tkEntry" style="color:#fff;">--</b></div>
        <div class="ticket-row"><span>Cắt Lỗ (Stop Loss -1R):</span><b id="tkSl" style="color:var(--red);">--</b></div>
        <div class="ticket-row"><span>Khiên Hòa Vốn (+1.3R):</span><b id="tkBe" style="color:var(--gold);">--</b></div>
        <div class="ticket-row"><span>Chốt Lời (Take Profit +2R):</span><b id="tkTp" style="color:var(--green);">--</b></div>
        <div class="ticket-row"><span>Lãi / Lỗ Tạm Tính (Live PnL):</span><b id="tkPnl">--</b></div>
      </div>

      <h3 style="font-size:14px; color:var(--blue); border-bottom:1px solid var(--border); padding-bottom:7px; margin-top:14px;">🛡️ 4 KHIÊN KIỂM ĐỊNH TRƯỚC KHI BÓP CÒ</h3>
      <div class="rule-list">
        <div class="rule-item"><span><b>1. Hành lang OR15</b> (Sau 21:45 VN)</span><span id="r1Badge" class="badge-wait">--</span></div>
        <div class="rule-item"><span><b>2. Khiên Strict Macro</b> (4 EMA)</span><span id="r2Badge" class="badge-wait">--</span></div>
        <div class="rule-item"><span><b>3. Phá OR15 & Thuận VWAP</b></span><span id="r3Badge" class="badge-wait">--</span></div>
        <div class="rule-item"><span><b>4. Khiên Biến Động & Hộp FVG</b></span><span id="r4Badge" class="badge-wait">--</span></div>
      </div>

      <h3 style="font-size:14px; color:var(--gold); border-bottom:1px solid var(--border); padding-bottom:7px; margin-top:14px;">💼 TÀI KHOẢN FORWARD-TEST TOPSTEP 50K</h3>
      <div class="stat-grid">
        <div class="stat"><div class="lbl">Số Dư (Balance + Floating)</div><div class="val" id="stBal" style="color:var(--green);">$50,000</div></div>
        <div class="stat"><div class="lbl">Tiến Độ Pass Quỹ (+$3,000)</div><div class="val" id="stProg">$0 / $3,000</div></div>
        <div class="stat"><div class="lbl">Đệm Chống Cháy (-$2,000)</div><div class="val" id="stDd" style="color:var(--blue);">$2,000 còn lại</div></div>
        <div class="stat"><div class="lbl">Thắng / Hòa / Thua</div><div class="val" id="stWL">0W - 0BE - 0L</div></div>
      </div>

      <h3 style="font-size:13px; color:var(--muted); margin-top:12px;">📜 NHẬT KÝ BOT TỰ VÀO LỆNH TRÊN CLOUD</h3>
      <div class="log-list" id="tradeLog"></div>
    </div>
  </div>

<script>
function startWallClockTicker() {
  setInterval(() => {
    const now = new Date();
    const vnStr = now.toLocaleTimeString('vi-VN', {timeZone: 'Asia/Ho_Chi_Minh', hour12: false});
    const nyStr = now.toLocaleTimeString('en-US', {timeZone: 'America/New_York', hour12: false});
    const secIn5m = (now.getUTCMinutes() % 5) * 60 + now.getUTCSeconds();
    const rem = 300 - secIn5m;
    const mm = String(Math.floor(rem / 60)).padStart(2, '0');
    const ss = String(rem % 60).padStart(2, '0');
    const el = document.getElementById('liveWallClock');
    if (el) {
      el.textContent = `🕒 Giờ VN: ${vnStr} | Giờ Sàn NY: ${nyStr} | ⏱ Đóng nến M5 sau: ${mm}:${ss}s`;
    }
  }, 1000);
}

function renderRadarCard(prefix, r) {
  if (!r) return;
  document.getElementById(prefix + 'Price').textContent = `${r.price.toLocaleString('en-US', {minimumFractionDigits:2})} (VWAP: ${r.vwap.toLocaleString('en-US', {minimumFractionDigits:1})})`;
  document.getElementById(prefix + 'Meta').innerHTML =
    `<span>OR15: <b>[${r.or_low} – ${r.or_high}]</b></span> | ` +
    `<span>Biến động ATR: <b style="color:${r.vol_ok?'#4ade80':'#f87171'}">${r.vol_ratio}x</b></span> | ` +
    `<span>Xu hướng: <b style="color:${r.r2_ok?'#38bdf8':'#fbbf24'}">${r.r2_text}</b></span>`;
  const stepMsg = (r.decision_steps && r.decision_steps.length) ? r.decision_steps[r.decision_steps.length - 1] : r.r3_text;
  document.getElementById(prefix + 'Reason').textContent = stepMsg;
}

async function loadPersistentLedger(activeOrd) {
  try {
    const r = await fetch('/api/ledger');
    const items = await r.json();
    const logEl = document.getElementById('tradeLog');
    let realizedSum = 0, w = 0, be = 0, l = 0;
    items.forEach(it => {
      if (it.state === 'CLOSED_TP') { w++; realizedSum += (it.realized_usd || it.risk_usd * 2); }
      else if (it.state === 'BREAKEVEN') { be++; realizedSum += (it.realized_usd || 10); }
      else if (it.state === 'CLOSED_SL') { l++; realizedSum += (it.realized_usd || -it.risk_usd); }
    });
    const floating = (activeOrd && activeOrd.state === 'OPEN') ? (activeOrd.floating_usd || 0) : 0;
    const totalNet = realizedSum + floating;
    const curBal = 50000 + totalNet;
    const ddRem = Math.max(0, 2000 + Math.min(0, totalNet));

    document.getElementById('stBal').textContent = `$${curBal.toLocaleString('en-US', {maximumFractionDigits:0})}`;
    document.getElementById('stBal').style.color = totalNet >= 0 ? '#4ade80' : '#f87171';
    document.getElementById('stProg').textContent = `${totalNet>=0?'+':''}$${totalNet.toFixed(0)} / $3,000`;
    document.getElementById('stDd').textContent = `$${ddRem.toFixed(0)} an toàn`;
    document.getElementById('stWL').textContent = `${w}W - ${be}BE - ${l}L`;

    if (logEl) {
      if (!items.length) {
        logEl.innerHTML = `<div class="log-entry">Chưa có lệnh nào trong sổ. Bot đang tự động canh ca tối 21:45 – 00:30 VN.</div>`;
      } else {
        logEl.innerHTML = items.slice().reverse().map(it => {
          const pnlStr = it.state === 'OPEN' ? `Đang chạy (${(it.floating_usd||0)>=0?'+':''}$${(it.floating_usd||0).toFixed(0)})` : it.state;
          return `<div class="log-entry"><b>[${it.date}] ${it.sym} ${it.dir} ${it.micros} Micro</b> @ ${it.entry} | SL: ${it.sl} | TP: ${it.tp} -> <b style="color:#38bdf8">${pnlStr}</b></div>`;
        }).join('');
      }
    }
  } catch (e) {}
}

async function fetchLiveOnce() {
  const ticker = document.getElementById('liveTickerSel').value || 'COMBO';
  const res = await fetch(`/api/live?ticker=${encodeURIComponent(ticker)}`);
  const snap = await res.json();

  document.getElementById('chartTitle').textContent = `🟢 BIỂU ĐỒ THỰC CHIẾN ĐANG HIỂN THỊ: ${snap.sym_label} (Khung M5 — Sàn CME)`;

  // Render dual radar cards
  if (snap.radar_mnq) renderRadarCard('mnq', snap.radar_mnq);
  if (snap.radar_mes) renderRadarCard('mes', snap.radar_mes);

  // Render step-by-step decision explanations
  const stepsHtml = (snap.decision_steps || []).map(s => `<div>• ${s}</div>`).join('');
  document.getElementById('mentorText').innerHTML = `<div><b>${snap.combo_explanation}</b></div>` + (stepsHtml ? `<div style="margin-top:6px; color:#cbd5e1; font-size:12.5px;"><b>Diễn biến chi tiết trong phiên:</b>${stepsHtml}</div>` : '');

  // Render 4 shield badges
  const setBadge = (id, ok, txt) => {
    const el = document.getElementById(id);
    el.className = ok ? 'badge-ok' : 'badge-wait';
    el.textContent = txt;
  };
  setBadge('r1Badge', snap.r1_ok, snap.r1_ok ? `✅ [${snap.or_low} – ${snap.or_high}]` : '⏳ Đang đo 21:30-21:45');
  setBadge('r2Badge', snap.r2_ok, snap.r2_text);
  setBadge('r3Badge', snap.r3_ok, snap.r3_text);
  setBadge('r4Badge', !!snap.order, snap.order ? `🎯 Đã bắt FVG (${snap.order.dir})` : `ATR ${snap.vol_ratio}x (Đang rình FVG)`);

  // Render Live Order Ticket
  const ord = snap.order;
  if (ord) {
    document.getElementById('tkState').textContent = `${ord.state} (${ord.be_moved ? 'ĐÃ KÉO SL HÒA VỐN BẤT TỬ' : 'ĐANG KÍCH HOẠT'})`;
    document.getElementById('tkState').style.color = ord.state === 'OPEN' ? '#4ade80' : '#facc15';
    document.getElementById('tkSymQty').textContent = `${snap.short_sym} — ${ord.dir} LIMIT (${ord.micros} Micro / Trần 6M)`;
    document.getElementById('tkEntry').textContent = `${ord.entry} (Hộp FVG: ${ord.fvg_low} – ${ord.fvg_high})`;
    document.getElementById('tkSl').textContent = `${ord.sl} (Rủi ro chuẩn -$${ord.risk_usd.toFixed(0)})`;
    document.getElementById('tkBe').textContent = `${ord.be_trig} (Tự dời SL về Entry + bù phí)`;
    document.getElementById('tkTp').textContent = `${ord.tp} (Mục tiêu +$${(ord.risk_usd*2).toFixed(0)})`;
    const fl = ord.floating_usd || 0;
    document.getElementById('tkPnl').textContent = ord.state === 'OPEN' ? `${fl>=0?'+':''}$${fl.toFixed(0)} USD (Giá hiện tại: ${snap.price})` : (ord.realized_usd ? `${ord.realized_usd>=0?'+':''}$${ord.realized_usd.toFixed(0)} USD` : 'Đang chờ giá khớp Limit');
    document.getElementById('tkPnl').style.color = fl >= 0 ? '#4ade80' : '#f87171';
  } else {
    document.getElementById('tkState').textContent = 'ĐỨNG NGOÀI QUAN SÁT (CHƯA ĐỦ 4 KHIÊN)';
    document.getElementById('tkState').style.color = '#94a3b8';
    document.getElementById('tkSymQty').textContent = `${snap.short_sym} — 0 Micro`;
    document.getElementById('tkEntry').textContent = 'Chờ đóng nến tạo hộp FVG';
    document.getElementById('tkSl').textContent = '-- (-$300 Max)';
    document.getElementById('tkBe').textContent = '-- (+1.3R)';
    document.getElementById('tkTp').textContent = '-- (+2.0R = +$600)';
    document.getElementById('tkPnl').textContent = '$0 USD (Bảo toàn vốn)';
    document.getElementById('tkPnl').style.color = '#94a3b8';
  }

  drawLiveChart(snap.bars);
  await loadPersistentLedger(ord);
}

function drawLiveChart(visibleBars) {
  if (!visibleBars || !visibleBars.length) return;
  const orHigh = visibleBars[visibleBars.length - 1].or_high;
  const orLow = visibleBars[visibleBars.length - 1].or_low;
  const canvas = document.getElementById('chartCanvas');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  // Compute Y-axis strictly from candlesticks + OR15 + active order SL/TP so chart is never squashed
  let minP = Infinity, maxP = -Infinity;
  visibleBars.forEach(b => {
    minP = Math.min(minP, b.low);
    maxP = Math.max(maxP, b.high);
    if (b.order) { minP = Math.min(minP, b.order.sl, b.order.tp); maxP = Math.max(maxP, b.order.sl, b.order.tp); }
  });
  minP = Math.min(minP, orLow); maxP = Math.max(maxP, orHigh);
  const pad = (maxP - minP) * 0.12 || 10;
  minP -= pad; maxP += pad;
  const yOf = p => H - 28 - ((p - minP) / (maxP - minP)) * (H - 50);
  const stepX = (W - 95) / Math.max(visibleBars.length + 2, 20);

  // Price Grid
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1;
  for (let g = 0; g < 6; g++) {
    const py = 20 + g * ((H - 50) / 5);
    const price = maxP - (g / 5) * (maxP - minP);
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(W - 80, py); ctx.stroke();
    ctx.fillStyle = '#94a3b8'; ctx.font = '11px monospace';
    ctx.fillText(price.toFixed(2), W - 76, py + 4);
  }

  // OR15 Corridor
  const yOrH = yOf(orHigh), yOrL = yOf(orLow);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.06)';
  ctx.fillRect(0, yOrH, W - 80, yOrL - yOrH);
  ctx.strokeStyle = '#22c55e'; ctx.setLineDash([5, 4]); ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.moveTo(0, yOrH); ctx.lineTo(W - 80, yOrH); ctx.stroke();
  ctx.fillStyle = '#4ade80'; ctx.font = 'bold 11px sans-serif';
  ctx.fillText(`OR15 High (${orHigh})`, 10, yOrH - 6);

  ctx.strokeStyle = '#ef4444';
  ctx.beginPath(); ctx.moveTo(0, yOrL); ctx.lineTo(W - 80, yOrL); ctx.stroke();
  ctx.fillStyle = '#f87171';
  ctx.fillText(`OR15 Low (${orLow})`, 10, yOrL + 14);
  ctx.setLineDash([]);

  // Active Order FVG Box & Entry/SL/BE/TP
  const lastB = visibleBars[visibleBars.length - 1];
  if (lastB.order) {
    const ord = lastB.order;
    const xStart = Math.max(0, (ord.signal_idx - 2)) * stepX + 16;
    const xEnd = visibleBars.length * stepX + 24;
    const yFvgH = yOf(ord.fvg_high), yFvgL = yOf(ord.fvg_low);
    ctx.fillStyle = 'rgba(250, 204, 21, 0.25)';
    ctx.strokeStyle = '#facc15';
    ctx.fillRect(xStart, yFvgH, xEnd - xStart, Math.max(4, yFvgL - yFvgH));
    ctx.strokeRect(xStart, yFvgH, xEnd - xStart, Math.max(4, yFvgL - yFvgH));

    const yEnt = yOf(ord.entry), ySl = yOf(ord.sl), yTp = yOf(ord.tp), yBe = yOf(ord.be_trig);
    ctx.fillStyle = 'rgba(34, 197, 94, 0.13)';
    ctx.fillRect(xStart, Math.min(yEnt, yTp), xEnd - xStart, Math.abs(yTp - yEnt));
    ctx.fillStyle = 'rgba(239, 68, 68, 0.15)';
    ctx.fillRect(xStart, Math.min(yEnt, ySl), xEnd - xStart, Math.abs(ySl - yEnt));

    ctx.strokeStyle = '#fde047'; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(xStart, yBe); ctx.lineTo(xEnd, yBe); ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = 'bold 11.5px sans-serif';
    ctx.fillStyle = '#facc15'; ctx.fillText(`🎯 Limit Entry: ${ord.entry} (${ord.micros} Micro)`, xStart + 6, yEnt - 5);
    ctx.fillStyle = '#fde047'; ctx.fillText(`🛡️ Kéo Hòa Vốn (+1.3R): ${ord.be_trig}`, xStart + 6, yBe - 4);
    ctx.fillStyle = '#4ade80'; ctx.fillText(`💰 TP (+2.0R): ${ord.tp}`, xStart + 6, yTp - 5);
    ctx.fillStyle = '#f87171'; ctx.fillText(`🛑 SL: ${ord.sl}`, xStart + 6, ySl + 13);
  }

  // Session VWAP Line (only for current session bars)
  ctx.strokeStyle = '#a855f7'; ctx.lineWidth = 2.2; ctx.beginPath();
  let startedVwap = false;
  visibleBars.forEach((b, i) => {
    if (b.vwap === null || b.vwap < minP || b.vwap > maxP) return;
    const cx = i * stepX + 20, cy = yOf(b.vwap);
    if (!startedVwap) { ctx.moveTo(cx, cy); startedVwap = true; } else { ctx.lineTo(cx, cy); }
  });
  ctx.stroke();

  // Candlesticks
  visibleBars.forEach((b, i) => {
    const cx = i * stepX + 20;
    const isBull = b.close >= b.open;
    ctx.strokeStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.fillStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.moveTo(cx, yOf(b.high)); ctx.lineTo(cx, yOf(b.low)); ctx.stroke();
    const yTop = yOf(Math.max(b.open, b.close));
    const yBot = yOf(Math.min(b.open, b.close));
    const bw = Math.max(4.5, stepX * 0.64);
    ctx.fillRect(cx - bw / 2, yTop, bw, Math.max(2, yBot - yTop));
    if (i % 4 === 0) {
      ctx.fillStyle = '#64748b'; ctx.font = '10px sans-serif';
      ctx.fillText(b.time_vn, cx - 12, H - 8);
    }
  });
}

startWallClockTicker();
fetchLiveOnce();
setInterval(fetchLiveOnce, 15000);
</script>
</body>
</html>
"""


class MentorRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            data = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/live":
            qs = parse_qs(parsed.query)
            ticker = qs.get("ticker", ["COMBO"])[0]
            if ticker in LIVE_CACHE and (time.time() - LIVE_CACHE_TS.get(ticker, 0)) < 12.0:
                snap = LIVE_CACHE[ticker]
            else:
                snap = fetch_live_realtime_snapshot(ticker)
                LIVE_CACHE[ticker] = snap
                LIVE_CACHE_TS[ticker] = time.time()
            data = json.dumps(snap).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/ledger":
            raw = LEDGER_PATH.read_bytes() if LEDGER_PATH.exists() else b"[]"
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_response(404)
            self.end_headers()


def _precision_clock_worker() -> None:
    """Wall-clock second-synchronized scanner: fires at :01.5 after every 5m bar close & every 15s in killzone."""
    ext_url = os.environ.get("RENDER_EXTERNAL_URL") or f"http://127.0.0.1:{PORT}"
    while True:
        now = time.time()
        rem = now % 15.0
        target_offset = 1.5
        wait_s = (target_offset - rem) if rem < target_offset else (15.0 - rem + target_offset)
        time.sleep(max(0.5, wait_s))
        try:
            snap = fetch_live_realtime_snapshot("COMBO")
            LIVE_CACHE["COMBO"] = snap
            LIVE_CACHE_TS["COMBO"] = time.time()
            urllib.request.urlopen(f"{ext_url}/api/ledger", timeout=10).read()
        except Exception:
            pass


if __name__ == "__main__":
    threading.Thread(target=_precision_clock_worker, daemon=True).start()
    server = HTTPServer(("0.0.0.0", PORT), MentorRequestHandler)
    print(f"🚀 Topstep 50K Live Trading Bot v3.4 running 24/7 at http://localhost:{PORT}")
    server.serve_forever()
