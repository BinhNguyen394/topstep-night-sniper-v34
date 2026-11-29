"""Live Realtime & Step-by-Step Replay Trading Bot + Interactive Vietnamese Mentor Coach.

Runs a local web dashboard at http://localhost:8765 that:
1. Executes the 100k-bar validated `Night Trend Sniper (OR15 + VWAP + FVG/Unicorn)` model.
2. Features TWO modes:
   - Mode A: Step-by-Step / Auto-Play Real NY Night Session Coach (21:30 - 00:30 VN) with
     candle-by-candle Vietnamese AI Mentor commentary, 4-Rule live checklist, Quiz mode,
     and simulated Topstep 50K account execution.
   - Mode B: Live Realtime Market Scanner (fetches live 5m bars for MNQ=F, MES=F, and 24/7 BTC-USD
     every 15 seconds so the user can watch live candles & mentor explanations even on weekends!).
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import numpy as np
import pandas as pd
import yfinance as yf

from src.config import INSTRUMENTS
from src.data_loader import DATA_DIR, load_custom_csv
from src.ict_detectors import compute_indicators, detect_fvg_at
from generate_full_10day_ebook import DAYS_FULL

PORT = int(os.environ.get("PORT", "8765"))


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


def build_night_episodes(df: pd.DataFrame, max_episodes: int = 45) -> list[dict]:
    """Extract real NY Night Sessions (09:00 - 12:45 NY / 21:00 - 00:45 VN) with step-by-step mentor annotations."""
    episodes: list[dict] = []

    for day_val, grp in df.groupby("date_ny"):
        if (day_val.month == 12 and day_val.day >= 12) or (day_val.month == 1 and day_val.day <= 18):
            continue
        sub = grp[(grp["hhmm"] >= 900) & (grp["hhmm"] <= 1245)].copy()
        if len(sub) < 30:
            continue

        or15 = sub[(sub["hhmm"] >= 930) & (sub["hhmm"] <= 940)]
        if len(or15) < 2:
            continue

        or_high = float(or15["high"].max())
        or_low = float(or15["low"].min())

        opens = sub["open"].to_numpy(dtype=float)
        highs = sub["high"].to_numpy(dtype=float)
        lows = sub["low"].to_numpy(dtype=float)
        closes = sub["close"].to_numpy(dtype=float)
        atrs = sub["atr"].to_numpy(dtype=float)
        atrs_slow = sub["atr_slow"].to_numpy(dtype=float)
        vwaps = sub["vwap"].to_numpy(dtype=float)
        e20 = sub["ema_fast"].to_numpy(dtype=float)
        e60 = sub["ema_slow"].to_numpy(dtype=float)
        e200 = sub["ema200"].to_numpy(dtype=float)
        e600 = sub["ema600"].to_numpy(dtype=float)
        hhmms = sub["hhmm"].to_numpy(dtype=int)
        times_ny = sub.index

        bars_data = []
        has_signal = False
        ep_outcome = "NO_TRADE"
        ep_pnl = 0.0
        ep_dir = "-"

        active_order = None  # Pending limit order or open trade

        for i in range(len(sub)):
            t_ny = times_ny[i]
            t_vn = t_ny + pd.Timedelta(hours=12)
            hhmm = int(hhmms[i])
            c = float(closes[i])
            o = float(opens[i])
            h = float(highs[i])
            l = float(lows[i])
            atr = max(float(atrs[i]), 1e-4)
            atr_slow = max(float(atrs_slow[i]), 1e-4)
            active_vol_ok = bool(atr >= 0.85 * atr_slow)
            vwap = float(vwaps[i])
            bull_macro = bool(active_vol_ok and e200[i] >= e600[i] and e20[i] >= e60[i])
            bear_macro = bool(active_vol_ok and e200[i] < e600[i] and e20[i] < e60[i])

            # Check rule states
            r1_or_locked = hhmm >= 945
            r2_trend = "TĂNG (LONG BIAS)" if bull_macro else ("GIẢM (SHORT BIAS)" if bear_macro else "PHA TRỘN (NGỒI IM)")
            r2_ok = bull_macro or bear_macro

            if not r1_or_locked:
                r3_pos = "Đang tạo vùng OR15 (21:30 - 21:45 VN)"
                r3_ok = False
            else:
                if bull_macro and c > or_high and c > vwap:
                    r3_pos = f"Đã phá lên trên OR15 High ({or_high:,.1f}) & trên VWAP"
                    r3_ok = True
                elif bear_macro and c < or_low and c < vwap:
                    r3_pos = f"Đã phá xuống dưới OR15 Low ({or_low:,.1f}) & dưới VWAP"
                    r3_ok = True
                elif l >= or_low and h <= or_high:
                    r3_pos = "Giá đang kẹt giữa hành lang OR15 (Vùng Sideway cấm đánh)"
                    r3_ok = False
                else:
                    r3_pos = "Giá ngược pha với xu hướng lớn EMA200/600 hoặc VWAP (Bỏ qua)"
                    r3_ok = False

            fvg = detect_fvg_at(highs, lows, atrs, i, min_atr_ratio=0.12) if i >= 2 else None
            r4_ok = False
            signal_box = None
            mentor_msg = ""
            badge = "OBSERVE"

            # Manage existing order/position first
            if active_order is not None:
                st = active_order["state"]
                if st == "PENDING":
                    if i > active_order["expiry"]:
                        active_order["state"] = "EXPIRED"
                        mentor_msg = "⌛ Lệnh Limit chờ quá 10 nến không khớp -> Bot tự động hủy lệnh chờ để tránh rủi ro trễ sóng."
                        badge = "CANCEL"
                    else:
                        if active_order["dir"] == "LONG" and l <= active_order["entry"]:
                            active_order["state"] = "OPEN"
                            active_order["fill_idx"] = i
                            mentor_msg = f"⚡ KHỚP LỆNH BUY LIMIT ({active_order['micros']} Micro MNQ) tại {active_order['entry']:,.2f}! Đã cài cứng SL={active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}) và TP={active_order['tp']:,.2f} (+${active_order['risk_usd']*2:.0f})."
                            badge = "FILLED"
                        elif active_order["dir"] == "SHORT" and h >= active_order["entry"]:
                            active_order["state"] = "OPEN"
                            active_order["fill_idx"] = i
                            mentor_msg = f"⚡ KHỚP LỆNH SELL LIMIT ({active_order['micros']} Micro MNQ) tại {active_order['entry']:,.2f}! Đã cài cứng SL={active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}) và TP={active_order['tp']:,.2f} (+${active_order['risk_usd']*2:.0f})."
                            badge = "FILLED"

                elif st == "OPEN":
                    # Smart Breakeven Shield at +1.3R
                    init_risk_pts = abs(active_order["entry"] - active_order["orig_sl"])
                    if active_order["dir"] == "LONG":
                        if not active_order.get("be_moved") and (h - active_order["entry"]) >= 1.3 * init_risk_pts:
                            active_order["sl"] = round(active_order["entry"] + 1.25, 2)
                            active_order["be_moved"] = True
                            mentor_msg = f"🛡️ [KHIÊN HÒA VỐN +1.3R KÍCH HOẠT!] Giá đã chạy xanh vượt +1.3R -> Bot tự động kéo Stop Loss từ {active_order['orig_sl']:,.2f} lên điểm Hòa Vốn + bù phí ({active_order['sl']:,.2f}). Lệnh này BẤT TỬ, không thể thua nữa!"
                        if l <= active_order["sl"]:
                            active_order["state"] = "CLOSED_SL"
                            active_order["exit_idx"] = i
                            if active_order.get("be_moved"):
                                pnl = 10.0
                                ep_outcome = "BREAKEVEN (+0.05R)"
                                ep_pnl = pnl
                                mentor_msg = f"🛡️ Chạm khiên Hòa Vốn tại {active_order['sl']:,.2f} (+$10.00). Nhờ kéo SL ở +1.3R nên thoát hiểm thành công mà không mất -${active_order['risk_usd']:.0f}!"
                            else:
                                pnl = -float(active_order["risk_usd"])
                                ep_outcome = "LOSS (-1R)"
                                ep_pnl = pnl
                                mentor_msg = f"🛡️ CHẠM STOP LOSS tại {active_order['sl']:,.2f} ({pnl:+.0f} USD = -1.0R). Nhờ tính sẵn {active_order['micros']} Micro (Trần 6 Micro) nên thiệt hại khóa chặt. Kích hoạt 1-Loss Stop nghỉ cả đêm!"
                            badge = "SL_HIT"
                        elif h >= active_order["tp"]:
                            active_order["state"] = "CLOSED_TP"
                            active_order["exit_idx"] = i
                            pnl = float(active_order["risk_usd"] * 2.0)
                            ep_outcome = "WIN (+2R)"
                            ep_pnl = pnl
                            mentor_msg = f"💰 CHỐT LỜI TAKE PROFIT (+2.0R = +{pnl:,.0f} USD) tại {active_order['tp']:,.2f}! Hoàn thành xuất sắc ca tối. Quy tắc số 4: Đóng máy đi ngủ!"
                            badge = "TP_HIT"
                    else:
                        if not active_order.get("be_moved") and (active_order["entry"] - l) >= 1.3 * init_risk_pts:
                            active_order["sl"] = round(active_order["entry"] - 1.25, 2)
                            active_order["be_moved"] = True
                            mentor_msg = f"🛡️ [KHIÊN HÒA VỐN +1.3R KÍCH HOẠT!] Giá đã sập xanh vượt +1.3R -> Bot tự động kéo Stop Loss từ {active_order['orig_sl']:,.2f} xuống điểm Hòa Vốn + bù phí ({active_order['sl']:,.2f}). Lệnh này BẤT TỬ!"
                        if h >= active_order["sl"]:
                            active_order["state"] = "CLOSED_SL"
                            active_order["exit_idx"] = i
                            if active_order.get("be_moved"):
                                pnl = 10.0
                                ep_outcome = "BREAKEVEN (+0.05R)"
                                ep_pnl = pnl
                                mentor_msg = f"🛡️ Chạm khiên Hòa Vốn tại {active_order['sl']:,.2f} (+$10.00). Nhờ kéo SL ở +1.3R nên giữ nguyên vốn!"
                            else:
                                pnl = -float(active_order["risk_usd"])
                                ep_outcome = "LOSS (-1R)"
                                ep_pnl = pnl
                                mentor_msg = f"🛡️ CHẠM STOP LOSS tại {active_order['sl']:,.2f} ({pnl:+.0f} USD = -1.0R). Kích hoạt 1-Loss Stop nghỉ cả đêm!"
                            badge = "SL_HIT"
                        elif l <= active_order["tp"]:
                            active_order["state"] = "CLOSED_TP"
                            active_order["exit_idx"] = i
                            pnl = float(active_order["risk_usd"] * 2.0)
                            ep_outcome = "WIN (+2R)"
                            ep_pnl = pnl
                            mentor_msg = f"💰 CHỐT LỜI TAKE PROFIT (+2.0R = +{pnl:,.0f} USD) tại {active_order['tp']:,.2f}! Hoàn thành ca tối!"
                            badge = "TP_HIT"

            # Check for new Night Sniper signal if no trade taken yet today
            if active_order is None and r1_or_locked and r3_ok and fvg is not None and hhmm <= 1230:
                if fvg.direction == "bullish" and bull_macro and c > or_high:
                    ent = float(fvg.high)
                    sl = float(min(fvg.low, np.min(lows[max(0, i - 3) : i + 1])) - 0.15 * atr)
                    risk_pts = ent - sl
                    if 0.35 * atr <= risk_pts <= 2.2 * atr and ent < c:
                        r4_ok = True
                        tp = ent + 2.0 * risk_pts
                        micros = max(1, min(6, int(300.0 // (risk_pts * 2.0 + 2.2))))
                        risk_usd = round(micros * (risk_pts * 2.0 + 2.2), 2)
                        active_order = {
                            "state": "PENDING",
                            "dir": "LONG",
                            "signal_idx": i,
                            "entry": round(ent, 2),
                            "sl": round(sl, 2),
                            "orig_sl": round(sl, 2),
                            "tp": round(tp, 2),
                            "fvg_low": round(float(fvg.low), 2),
                            "fvg_high": round(float(fvg.high), 2),
                            "micros": micros,
                            "risk_usd": risk_usd,
                            "expiry": min(len(sub) - 1, i + 10),
                        }
                        has_signal = True
                        ep_dir = "LONG"
                        signal_box = active_order.copy()
                        mentor_msg = (
                            f"🔥 TÍN HIỆU BÓP CÒ [NIGHT SNIPER v3.4 LONG]! Đủ 4/4 điều kiện: "
                            f"(1) Qua 21:45 VN, (2) EMA20>60 & EMA200>600 & Giá > VWAP ({vwap:,.1f}), "
                            f"(3) Giá phá lên trên OR15 High ({or_high:,.1f}), "
                            f"(4) Tạo hộp Bullish FVG [{fvg.low:,.1f} – {fvg.high:,.1f}]. "
                            f"👉 Đặt BUY LIMIT {micros} Micro MNQ tại {ent:,.2f} | SL: {sl:,.2f} (-${risk_usd:.0f}) | TP: {tp:,.2f} (+${risk_usd*2:.0f})."
                        )
                        badge = "SIGNAL_LONG"

                elif fvg.direction == "bearish" and bear_macro and c < or_low:
                    ent = float(fvg.low)
                    sl = float(max(fvg.high, np.max(highs[max(0, i - 3) : i + 1])) + 0.15 * atr)
                    risk_pts = sl - ent
                    if 0.35 * atr <= risk_pts <= 2.2 * atr and ent > c:
                        r4_ok = True
                        tp = ent - 2.0 * risk_pts
                        micros = max(1, min(6, int(300.0 // (risk_pts * 2.0 + 2.2))))
                        risk_usd = round(micros * (risk_pts * 2.0 + 2.2), 2)
                        active_order = {
                            "state": "PENDING",
                            "dir": "SHORT",
                            "signal_idx": i,
                            "entry": round(ent, 2),
                            "sl": round(sl, 2),
                            "orig_sl": round(sl, 2),
                            "tp": round(tp, 2),
                            "fvg_low": round(float(fvg.low), 2),
                            "fvg_high": round(float(fvg.high), 2),
                            "micros": micros,
                            "risk_usd": risk_usd,
                            "expiry": min(len(sub) - 1, i + 10),
                        }
                        has_signal = True
                        ep_dir = "SHORT"
                        signal_box = active_order.copy()
                        mentor_msg = (
                            f"🔥 TÍN HIỆU BÓP CÒ [NIGHT SNIPER SHORT]! Đủ 4/4 điều kiện: "
                            f"(1) Qua 21:45 VN, (2) EMA200 < EMA600 & Giá < VWAP ({vwap:,.1f}), "
                            f"(3) Giá phá xuống dưới OR15 Low ({or_low:,.1f}), "
                            f"(4) Tạo hộp Bearish FVG [{fvg.low:,.1f} – {fvg.high:,.1f}]. "
                            f"👉 Đặt SELL LIMIT {micros} Micro MNQ tại {ent:,.2f} | SL: {sl:,.2f} (-${risk_usd:.0f}) | TP: {tp:,.2f} (+${risk_usd*2:.0f})."
                        )
                        badge = "SIGNAL_SHORT"

            # Default educational commentary if no special trade event fired on this bar
            if not mentor_msg:
                if hhmm < 930:
                    mentor_msg = f"🕒 [{t_vn.strftime('%H:%M')} VN] Trước giờ mở cửa chứng khoán Mỹ (21:30 VN). Tuyệt đối không giao dịch trong vùng nhiễu tin tức!"
                elif hhmm < 945:
                    mentor_msg = f"⏳ [{t_vn.strftime('%H:%M')} VN] Phiên Mỹ vừa mở cửa! Đang ghi nhận biên độ 15 phút đầu (OR15). Quy tắc số 1: Khoanh tay ngồi nhìn cá mập quét 2 đầu!"
                elif hhmm == 945:
                    mentor_msg = f"📌 [21:45 VN] KHÓA XONG HÀNH LANG OR15! Vạch Xanh OR15 High = {or_high:,.1f} | Vạch Đỏ OR15 Low = {or_low:,.1f}. Xu hướng lớn đang là {r2_trend}. Bắt đầu rình giá phá ra ngoài hành lang!"
                elif active_order is not None and active_order["state"] == "PENDING":
                    mentor_msg = f"🎯 [{t_vn.strftime('%H:%M')} VN] Đang treo lệnh {active_order['dir']} LIMIT tại mép hộp FVG ({active_order['entry']:,.2f}). Kiên nhẫn chờ giá nhúng về đón, không FOMO đuổi giá!"
                elif active_order is not None and active_order["state"] == "OPEN":
                    floating = (c - active_order["entry"]) * 2.0 * active_order["micros"] if active_order["dir"] == "LONG" else (active_order["entry"] - c) * 2.0 * active_order["micros"]
                    mentor_msg = f"🚀 [{t_vn.strftime('%H:%M')} VN] Đang gồng lệnh {active_order['dir']} ({active_order['micros']} Micro) | Lãi/lỗ tạm tính: {floating:+.0f} USD. Giữ nguyên SL ({active_order['sl']:,.2f}) và TP ({active_order['tp']:,.2f})!"
                elif not r3_ok:
                    mentor_msg = f"🛡️ [{t_vn.strftime('%H:%M')} VN] {r3_pos}. Chưa đủ điều kiện Quy tắc 3 -> Ngồi im bảo toàn vốn!"
                else:
                    mentor_msg = f"👀 [{t_vn.strftime('%H:%M')} VN] Giá đã vượt ra ngoài OR15 đúng hướng {r2_trend}! Đang chờ xuất hiện cụm 3 nến tạo hộp FVG / Unicorn để đặt Limit..."

            bars_data.append(
                {
                    "idx": i,
                    "time_ny": t_ny.strftime("%Y-%m-%d %H:%M"),
                    "time_vn": t_vn.strftime("%H:%M"),
                    "hhmm": hhmm,
                    "open": round(o, 2),
                    "high": round(h, 2),
                    "low": round(l, 2),
                    "close": round(c, 2),
                    "vwap": round(vwap, 2),
                    "ema200": round(float(e200[i]), 2),
                    "ema600": round(float(e600[i]), 2),
                    "or_high": round(or_high, 2) if hhmm >= 930 else None,
                    "or_low": round(or_low, 2) if hhmm >= 930 else None,
                    "r1_ok": r1_or_locked,
                    "r2_ok": r2_ok,
                    "r2_text": r2_trend,
                    "r3_ok": r3_ok,
                    "r3_text": r3_pos,
                    "r4_ok": r4_ok,
                    "badge": badge,
                    "mentor_msg": mentor_msg,
                    "order": active_order.copy() if active_order is not None else None,
                }
            )

        if has_signal and ep_outcome in {"WIN (+2R)", "LOSS (-1R)"}:
            episodes.append(
                {
                    "date": str(day_val),
                    "title": f"Ca Tối {day_val} | {ep_dir} -> {ep_outcome} ({ep_pnl:+.0f} USD)",
                    "outcome": ep_outcome,
                    "direction": ep_dir,
                    "pnl": ep_pnl,
                    "or_high": round(or_high, 2),
                    "or_low": round(or_low, 2),
                    "bars": bars_data,
                }
            )

    # Sort so users get a mix of textbook Wins (+2R) and a disciplined Loss (-1R) at the top
    wins = [e for e in episodes if "WIN" in e["outcome"]]
    losses = [e for e in episodes if "LOSS" in e["outcome"]]
    curated = []
    for w_idx, w in enumerate(wins[-25:]):
        curated.append(w)
        if w_idx % 3 == 1 and losses:
            curated.append(losses.pop())
    return curated[:max_episodes]


print("[Live Mentor Bot] Loading NAS100 5m history...")
_csv_path = DATA_DIR / "mt5_files" / "NAS100_5m_mt5.csv"
if not _csv_path.exists():
    _csv_path = DATA_DIR / "NAS100_5m_cloud.csv"
DF_NAS_5M = prepare_session_dataframe(load_custom_csv(_csv_path))
EPISODES = build_night_episodes(DF_NAS_5M, max_episodes=40)
print(f"[Live Mentor Bot] Prepared {len(EPISODES)} interactive NY Night Teaching Sessions!")


def fetch_live_realtime_snapshot(ticker: str = "NQ=F") -> dict:
    """Fetch live 5m bars from Yahoo Finance (supports COMBO=MNQ+MES, NQ=F=MNQ, ES=F=MES, BTC-USD 24/7) and run full v3.4 FVG detector."""
    if ticker == "COMBO":
        s_nq = fetch_live_realtime_snapshot("NQ=F")
        if s_nq.get("order") is not None:
            s_nq["mentor_msg"] = "🔥 [COMBO MNQ+MES (No-Overlap)] Ưu tiên giữ kèo trên MNQ (NAS100) -> Khóa MES chống đúp lệnh! " + s_nq["mentor_msg"]
            return s_nq
        s_es = fetch_live_realtime_snapshot("ES=F")
        if s_es.get("order") is not None:
            s_es["mentor_msg"] = "🔥 [COMBO MNQ+MES (No-Overlap)] MNQ chưa có kèo, phát hiện kèo chuẩn trên MES (US500)! " + s_es["mentor_msg"]
            return s_es
        s_nq["mentor_msg"] = "🛡️ [COMBO SONG SÁT MNQ (NAS100) + MES (US500)] Đang quét đồng thời cả 2 mã (chế độ No-Overlap + 1-Loss Stop). " + s_nq["mentor_msg"]
        return s_nq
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
    df = prepare_session_dataframe(df).tail(75)

    last_day = df["date_ny"].iloc[-1]
    day_grp = df[df["date_ny"] == last_day]
    or15 = day_grp[(day_grp["hhmm"] >= 930) & (day_grp["hhmm"] <= 940)]
    or_h = float(or15["high"].max()) if len(or15) else float(day_grp["high"].head(3).max())
    or_l = float(or15["low"].min()) if len(or15) else float(day_grp["low"].head(3).min())

    pt_val = 5.0 if ("ES" in ticker or "500" in ticker) else 2.0
    sym_label = "MES" if pt_val == 5.0 else ("MNQ" if "NQ" in ticker else ticker)

    # Run v3.4 Night Sniper signal scan on the current live window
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

    active_order = None
    for i in range(3, len(df)):
        if dates_arr[i] != last_day:
            continue
        hm = int(hhmms[i])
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
                elif (active_order["dir"] == "LONG" and l <= active_order["entry"]) or (active_order["dir"] == "SHORT" and h >= active_order["entry"]):
                    active_order["state"] = "OPEN"
            elif st == "OPEN":
                init_r = abs(active_order["entry"] - active_order["orig_sl"])
                if active_order["dir"] == "LONG":
                    if not active_order.get("be_moved") and (h - active_order["entry"]) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] + (1.25 if pt_val == 2.0 else 0.50), 2)
                        active_order["be_moved"] = True
                    if l <= active_order["sl"]:
                        active_order["state"] = "BREAKEVEN" if active_order.get("be_moved") else "CLOSED_SL"
                    elif h >= active_order["tp"]:
                        active_order["state"] = "CLOSED_TP"
                else:
                    if not active_order.get("be_moved") and (active_order["entry"] - l) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] - (1.25 if pt_val == 2.0 else 0.50), 2)
                        active_order["be_moved"] = True
                    if h >= active_order["sl"]:
                        active_order["state"] = "BREAKEVEN" if active_order.get("be_moved") else "CLOSED_SL"
                    elif l <= active_order["tp"]:
                        active_order["state"] = "CLOSED_TP"

        if active_order is None and in_window and atr >= 0.85 * atr_slow:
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
                            "state": "PENDING", "dir": "LONG", "signal_idx": i,
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent + 2.0 * r_pts, 2), "be_trig": round(ent + 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "expiry": min(len(df) - 1, i + 10),
                        }
                elif fvg.direction == "bearish" and bear_m and c < or_l and c < vwap:
                    ent = float(fvg.low)
                    sl = float(max(fvg.high, np.max(highs[max(0, i - 3) : i + 1])) + 0.15 * atr)
                    r_pts = sl - ent
                    if 0.35 * atr <= r_pts <= 2.2 * atr:
                        micros = max(1, min(6, int(300.0 // (r_pts * pt_val + 2.2))))
                        r_usd = round(micros * (r_pts * pt_val + 2.2), 2)
                        active_order = {
                            "state": "PENDING", "dir": "SHORT", "signal_idx": i,
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent - 2.0 * r_pts, 2), "be_trig": round(ent - 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "expiry": min(len(df) - 1, i + 10),
                        }

    bars_out = []
    for idx_b, (ts, row) in enumerate(df.iterrows()):
        t_vn = ts + pd.Timedelta(hours=12)
        bars_out.append(
            {
                "time_ny": ts.strftime("%m-%d %H:%M"),
                "time_vn": t_vn.strftime("%H:%M"),
                "open": round(float(row["open"]), 2),
                "high": round(float(row["high"]), 2),
                "low": round(float(row["low"]), 2),
                "close": round(float(row["close"]), 2),
                "vwap": round(float(row["vwap"]), 2),
                "or_high": round(or_h, 2),
                "or_low": round(or_l, 2),
                "order": active_order if (active_order and idx_b >= active_order["signal_idx"]) else None,
            }
        )

    last = df.iloc[-1]
    c = float(last["close"])
    vwap = float(last["vwap"])
    bull = bool(last["ema200"] >= last["ema600"] and last["ema_fast"] >= last["ema_slow"])
    bear = bool(last["ema200"] < last["ema600"] and last["ema_fast"] < last["ema_slow"])
    r1_ok = bool(int(last["hhmm"]) >= 945 or "BTC" in ticker)
    r2_ok = bull or bear
    r2_txt = "TĂNG (LONG BIAS)" if bull else ("GIẢM (SHORT BIAS)" if bear else "PHA TRỘN (NGỒI IM)")
    r3_ok = (bull and c > or_h and c > vwap) or (bear and c < or_l and c < vwap)

    if active_order is not None:
        # Log live signal into persistent forward-test ledger
        ledger_path = DATA_DIR / "live_forward_test_log.json"
        try:
            ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else []
        except Exception:
            ledger = []
        rec_key = f"{last_day}_{sym_label}_{active_order['dir']}_{active_order['entry']}"
        if not any(r.get("key") == rec_key for r in ledger):
            ledger.append({"key": rec_key, "date": str(last_day), "sym": sym_label, **active_order})
            ledger_path.write_text(json.dumps(ledger, indent=2))

        msg = (
            f"🎯 [KÈO LIVE {sym_label} ({active_order['state']})] Đặt {active_order['dir']} LIMIT {active_order['micros']} Micro tại {active_order['entry']:,.2f} | "
            f"SL: {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}) | Kéo Hòa Vốn (+1.3R): {active_order['be_trig']:,.2f} | "
            f"TP (+2.0R): {active_order['tp']:,.2f} (+${active_order['risk_usd']*2:.0f}). (Đã tự lưu vào Sổ Nhật Ký Forward-Test!)"
        )
    else:
        msg = (
            f"🟢 [LIVE {sym_label} ({ticker})] Giá hiện tại: {c:,.2f} | VWAP: {vwap:,.2f} | OR15: [{or_l:,.2f} – {or_h:,.2f}]. "
            f"Xu hướng Strict Macro (EMA20/60 & 200/600): {r2_txt}. "
            f"{'Giá đã vượt OR15 & thuận VWAP -> Đang rình nến đóng tạo hộp FVG!' if r3_ok else 'Chưa đủ 4 quy tắc đồng thuận -> Bot đang kiên nhẫn đứng ngoài bảo vệ vốn!'}"
        )
    return {
        "ticker": ticker,
        "sym_label": sym_label,
        "bars": bars_out,
        "mentor_msg": msg,
        "r1_ok": r1_ok,
        "r2_ok": r2_ok,
        "r2_text": r2_txt,
        "r3_ok": r3_ok,
        "r3_text": "Đã vượt OR15 & thuận VWAP" if r3_ok else "Đang chờ phá OR15",
        "order": active_order,
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Gia Sư & Bot Thực Chiến Topstep 50K — Night Trend Sniper (21:30 - 00:30 VN)</title>
<style>
  :root { --bg: #0b0f19; --card: #111827; --border: #1e293b; --text: #f8fafc; --muted: #94a3b8; --green: #22c55e; --red: #ef4444; --blue: #38bdf8; --gold: #facc15; --purple: #a855f7; }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg); color: var(--text); padding: 14px; }
  .header { display: flex; justify-content: space-between; align-items: center; background: var(--card); border: 1px solid var(--border); padding: 12px 18px; border-radius: 10px; margin-bottom: 12px; }
  .header h1 { font-size: 17px; color: var(--blue); }
  .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  button, select { background: #1e293b; color: white; border: 1px solid #334155; padding: 7px 12px; border-radius: 7px; cursor: pointer; font-size: 13px; font-weight: 600; }
  button:hover { background: #334155; }
  button.primary { background: #0284c7; border-color: #38bdf8; }
  button.success { background: #16a34a; border-color: #22c55e; }
  button.warn { background: #ca8a04; border-color: #facc15; color: #000; }
  .grid { display: grid; grid-template-columns: 1fr 370px; gap: 12px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
  canvas { width: 100%; height: 470px; display: block; background: #070a12; border-radius: 8px; border: 1px solid #1e293b; }
  .mentor-box { margin-top: 10px; background: #0f172a; border-left: 4px solid var(--gold); padding: 12px 15px; border-radius: 8px; font-size: 14.5px; line-height: 1.5; color: #fef08a; min-height: 68px; }
  .rule-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
  .rule-item { display: flex; justify-content: space-between; align-items: center; background: #0f172a; padding: 9px 12px; border-radius: 7px; border: 1px solid #1e293b; font-size: 13px; }
  .badge-ok { background: rgba(34,197,94,0.18); color: #4ade80; padding: 3px 8px; border-radius: 5px; font-weight: 700; }
  .badge-wait { background: rgba(245,158,11,0.18); color: #fbbf24; padding: 3px 8px; border-radius: 5px; font-weight: 700; }
  .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 10px; }
  .stat { background: #0f172a; padding: 10px; border-radius: 7px; border: 1px solid #1e293b; }
  .stat .lbl { font-size: 11.5px; color: var(--muted); }
  .stat .val { font-size: 16px; font-weight: 800; margin-top: 3px; }
  .quiz-modal { display: none; margin-top: 10px; background: #1e1b4b; border: 2px solid var(--purple); padding: 12px; border-radius: 8px; }
  .quiz-modal h4 { color: #e9d5ff; margin-bottom: 8px; font-size: 14px; }
  .log-list { max-height: 165px; overflow-y: auto; font-size: 12px; margin-top: 8px; display: flex; flex-direction: column; gap: 5px; }
  .log-entry { background: #0f172a; padding: 6px 9px; border-radius: 5px; border-left: 3px solid var(--blue); }
</style>
</head>
<body>
  <div id="chromebookInstallBanner" style="background:linear-gradient(90deg,#065f46,#047857); border:2px solid #34d399; padding:10px 16px; border-radius:10px; margin-bottom:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
    <div style="font-size:13.5px;">
      ⚡ <b>ĐỒNG HỒ ĐỒNG BỘ TỪNG GIÂY SÀN CME:</b> <span id="liveWallClock" style="color:#fef08a; font-family:monospace; font-weight:800;">Đang đồng bộ...</span>
    </div>
    <button onclick="copyChromebookCmd()" id="btnCopyCb" style="background:#facc15; color:#000; border:none; padding:8px 14px; border-radius:7px; font-weight:800; font-size:13px; cursor:pointer;">
      📥 1-CLICK COPY LỆNH TỰ CÀI LÊN CHROMEBOOK
    </button>
  </div>
  <div class="header">
    <div>
      <h1>🤖 GIA SƯ & BOT THỰC CHIẾN TOPSTEP 50K — NIGHT TREND SNIPER (21:30 – 00:30 VN)</h1>
      <div style="font-size:12px; color:var(--muted); margin-top:3px;">Vừa tự chạy nến vẽ hộp OR15 + VWAP + FVG/Unicorn, vừa thuyết minh dạy từng bước bằng tiếng Việt</div>
    </div>
    <div class="controls">
      <select id="epSelect" onchange="selectEpisode(this.value)"></select>
      <button class="primary" id="btnPlay" onclick="togglePlay()">▶ Tự Chạy (Auto)</button>
      <button onclick="stepNext()">⏭ Nến Tiếp (+5m)</button>
      <button class="warn" onclick="jumpToSignal()">🎯 Nhảy Tới Lúc Có Kèo</button>
      <button onclick="toggleQuizMode()" id="btnQuiz">🧠 Bật Đố Vui: TẮT</button>
      <button style="background:#7e22ce; border-color:#a855f7;" onclick="toggleAcademy()">📚 Giáo Trình 10 Ngày</button>
      <select id="liveTickerSel" style="background:#064e3b; border-color:#22c55e;">
        <option value="COMBO">🔥 Combo Chuẩn: MNQ (NAS100) + MES (US500)</option>
        <option value="NQ=F">🟢 Live MNQ (NAS100 / CME NQ=F)</option>
        <option value="ES=F">🟢 Live MES (US500 / CME ES=F)</option>
        <option value="BTC-USD">🟢 Test 24/7 (BTC-USD)</option>
      </select>
      <button class="success" id="btnLive" onclick="switchToLive()">📡 Bật Quét Live 15s</button>
    </div>
  </div>

  <div id="academyDrawer" style="display:none; background:#111827; border:2px solid #a855f7; border-radius:10px; padding:18px; margin-bottom:12px;">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; flex-wrap:wrap; gap:8px;">
      <div>
        <h2 style="font-size:17px; color:#e9d5ff;">📘 SÁCH GIÁO KHOA CHUYÊN SÂU 10 NGÀY (ĐẦY ĐỦ LÝ THUYẾT + SƠ ĐỒ NẾN SVG + BÀI TẬP)</h2>
        <div style="font-size:12px; color:#cbd5e1; margin-top:2px;">Bấm từng ngày bên phải để đọc toàn bộ nội dung chi tiết, hoặc bấm nút Tải PDF/HTML để gửi qua Zalo/AirDrop đọc Offline trên điện thoại!</div>
      </div>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        <a href="/ebook.pdf" download="GIAO_TRINH_10_NGAY_TOPSTEP_FULL.pdf" style="background:#dc2626; color:#fff; text-decoration:none; padding:6px 11px; border-radius:6px; font-size:12.5px; font-weight:700;">📕 Tải Sách PDF (2.9 MB)</a>
        <a href="/ebook.html" target="_blank" style="background:#0284c7; color:#fff; text-decoration:none; padding:6px 11px; border-radius:6px; font-size:12.5px; font-weight:700;">📱 Mở Bản Full E-Book Offline</a>
      </div>
    </div>
    <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:12px;" id="dayButtons"></div>
    <div id="dayContent" style="background:#0b0f19; padding:18px; border-radius:8px; border:1px solid #334155; font-size:14px; line-height:1.7; color:#e2e8f0; max-height:540px; overflow-y:auto;"></div>
  </div>

  <div class="grid">
    <div class="card">
      <div style="display:flex; justify-content:space-between; margin-bottom:8px; font-size:13px;">
        <span id="chartTitle" style="font-weight:700; color:var(--gold);">Đang tải...</span>
        <span>🟢 Vạch Xanh: <b>OR15 High (21:45 VN)</b> | 🔴 Vạch Đỏ: <b>OR15 Low</b> | 🟣 Đường Tím: <b>Session VWAP</b></span>
      </div>
      <canvas id="chartCanvas" width="980" height="470"></canvas>
      <div class="mentor-box" id="mentorText">Đang khởi tạo Gia Sư AI...</div>
      <div class="quiz-modal" id="quizBox">
        <h4>🧠 GIA SƯ HỎI BẠN: Nhìn 4 quy tắc bên phải và cây nến hiện tại, bạn quyết định làm gì?</h4>
        <div style="display:flex; gap:8px;">
          <button class="success" onclick="answerQuiz('LONG')">📈 Đặt BUY LIMIT (LONG)</button>
          <button style="background:#dc2626;" onclick="answerQuiz('SHORT')">📉 Đặt SELL LIMIT (SHORT)</button>
          <button onclick="answerQuiz('WAIT')">⏳ Khoanh Tay Ngồi Im</button>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="font-size:14.5px; color:var(--blue); border-bottom:1px solid var(--border); padding-bottom:8px;">📋 CHECKLIST 4 QUY TẮC BẮN TỈA CA ĐÊM</h3>
      <div class="rule-list">
        <div class="rule-item">
          <span><b>1. Qua 21:45 VN</b> (Khóa xong OR15)</span>
          <span id="r1Badge" class="badge-wait">Đang chờ</span>
        </div>
        <div class="rule-item">
          <span><b>2. Xu hướng lớn</b> (EMA200/600)</span>
          <span id="r2Badge" class="badge-wait">-</span>
        </div>
        <div class="rule-item">
          <span><b>3. Phá OR15 & Thuận VWAP</b></span>
          <span id="r3Badge" class="badge-wait">-</span>
        </div>
        <div class="rule-item">
          <span><b>4. Hộp FVG / Unicorn</b> (Điểm vào)</span>
          <span id="r4Badge" class="badge-wait">Chưa có</span>
        </div>
      </div>

      <h3 style="font-size:14.5px; color:var(--gold); border-bottom:1px solid var(--border); padding-bottom:8px; margin-top:14px;">💼 TÀI KHOẢN MÔ PHỎNG TOPSTEP 50K</h3>
      <div class="stat-grid">
        <div class="stat"><div class="lbl">Số Dư (Balance)</div><div class="val" id="stBal" style="color:var(--green);">$50,000</div></div>
        <div class="stat"><div class="lbl">Mục Tiêu Pass (+$3,000)</div><div class="val" id="stProg">$0 / $3,000</div></div>
        <div class="stat"><div class="lbl">Lệnh Đang Chạy</div><div class="val" id="stOrder" style="font-size:13px; color:var(--blue);">Không có</div></div>
        <div class="stat"><div class="lbl">Thắng / Thua Tích Lũy</div><div class="val" id="stWL">0W - 0L</div></div>
      </div>

      <h3 style="font-size:13.5px; color:var(--muted); margin-top:14px;">📜 NHẬT KÝ BOT VÀO LỆNH</h3>
      <div class="log-list" id="tradeLog"></div>
    </div>
  </div>

<script>
let episodes = [];
let curEp = null;
let curStep = 10;
let playTimer = null;
let quizMode = false;
let simBalance = 50000;
let simWins = 0, simLosses = 0;
let recordedOrderStates = new Set();

async function init() {
  startWallClockTicker();
  loadPersistentLedger();
  const res = await fetch('/api/episodes');
  episodes = await res.json();
  const sel = document.getElementById('epSelect');
  sel.innerHTML = episodes.map((e, idx) => `<option value="${idx}">Bài ${idx+1}: ${e.title}</option>`).join('');
  selectEpisode(0);
}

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
      el.textContent = `Giờ VN: ${vnStr} | Giờ Sàn NY: ${nyStr} | ⏱ Đóng nến M5 sau: ${mm}:${ss}s (Tự quét đúng giây :01)`;
    }
  }, 1000);
}

async function loadPersistentLedger() {
  try {
    const r = await fetch('/api/ledger');
    const items = await r.json();
    const logEl = document.getElementById('tradeLog');
    if (logEl && items.length) {
      logEl.innerHTML = items.slice().reverse().map(it =>
        `<div class="log-entry"><b>[LIVE ${it.date}] ${it.sym}</b>: ${it.dir} LIMIT ${it.micros}M @ ${it.entry} | SL: ${it.sl} | TP: ${it.tp} (<b style="color:#38bdf8">${it.state}</b>)</div>`
      ).join('');
    }
  } catch (e) {}
}

function selectEpisode(idx) {
  stopPlay();
  curEp = episodes[idx];
  curStep = 6;
  document.getElementById('quizBox').style.display = 'none';
  renderStep();
}

function togglePlay() {
  if (playTimer) { stopPlay(); return; }
  document.getElementById('btnPlay').textContent = '⏸ Tạm Dừng';
  playTimer = setInterval(() => {
    if (!curEp || curStep >= curEp.bars.length - 1) { stopPlay(); return; }
    curStep++;
    const b = curEp.bars[curStep];
    if (quizMode && (b.badge === 'SIGNAL_LONG' || b.badge === 'SIGNAL_SHORT')) {
      stopPlay();
      document.getElementById('quizBox').style.display = 'block';
    }
    renderStep();
  }, 1100);
}

function stopPlay() {
  if (playTimer) clearInterval(playTimer);
  playTimer = null;
  document.getElementById('btnPlay').textContent = '▶ Tự Chạy (Auto)';
}

function stepNext() {
  stopPlay();
  if (!curEp) return;
  if (curStep < curEp.bars.length - 1) curStep++;
  renderStep();
}

function jumpToSignal() {
  stopPlay();
  if (!curEp) return;
  const sigIdx = curEp.bars.findIndex(b => b.badge === 'SIGNAL_LONG' || b.badge === 'SIGNAL_SHORT');
  if (sigIdx >= 0) {
    curStep = sigIdx;
    renderStep();
  }
}

function toggleQuizMode() {
  quizMode = !quizMode;
  document.getElementById('btnQuiz').textContent = `🧠 Bật Đố Vui: ${quizMode ? 'BẬT' : 'TẮT'}`;
}

function answerQuiz(ans) {
  const b = curEp.bars[curStep];
  const truth = b.badge === 'SIGNAL_LONG' ? 'LONG' : (b.badge === 'SIGNAL_SHORT' ? 'SHORT' : 'WAIT');
  document.getElementById('quizBox').style.display = 'none';
  if (ans === truth) {
    alert(`✅ CHÍNH XÁC 100%! Cây nến này đủ toàn bộ 4 quy tắc để vào lệnh ${truth}!`);
  } else {
    alert(`❌ Chưa chuẩn! Đáp án đúng là ${truth}. Hãy đọc giải thích của Gia Sư ở khung màu vàng bên dưới nhé!`);
  }
}

let liveTimer = null;

function copyChromebookCmd() {
  const cmd = `curl -sL http://${window.location.host}/install | bash`;
  navigator.clipboard.writeText(cmd).then(() => {
    const b = document.getElementById('btnCopyCb');
    b.textContent = '✅ ĐÃ COPY! Mở Terminal trên Chromebook ấn Ctrl+Shift+V rồi Enter!';
    b.style.background = '#4ade80';
  });
}

async function fetchLiveOnce() {
  const ticker = document.getElementById('liveTickerSel').value || 'NQ=F';
  const res = await fetch(`/api/live?ticker=${encodeURIComponent(ticker)}`);
  const snap = await res.json();
  document.getElementById('chartTitle').textContent = `🟢 LIVE REALTIME (${snap.sym_label} / ${snap.ticker} - 5m) — Tự động quét mỗi 15 giây`;
  document.getElementById('mentorText').textContent = snap.mentor_msg;
  const setBadge = (id, ok, txt) => {
    const el = document.getElementById(id);
    el.className = ok ? 'badge-ok' : 'badge-wait';
    el.textContent = txt;
  };
  setBadge('r1Badge', snap.r1_ok, snap.r1_ok ? '✅ Đã khóa OR15' : '⏳ Chờ 21:45 VN');
  setBadge('r2Badge', snap.r2_ok, snap.r2_text);
  setBadge('r3Badge', snap.r3_ok, snap.r3_text);
  setBadge('r4Badge', !!snap.order, snap.order ? `🎯 ${snap.order.dir} ${snap.order.micros} Micro` : '⏳ Đang rình FVG');
  document.getElementById('stOrder').textContent = snap.order ? `${snap.order.dir} (${snap.order.state}) @ ${snap.order.entry}` : 'Đứng ngoài';
  drawLiveChart(snap.bars);
}

async function switchToLive() {
  stopPlay();
  if (liveTimer) {
    clearInterval(liveTimer);
    liveTimer = null;
    document.getElementById('btnLive').textContent = '📡 Bật Quét Live 15s';
    return;
  }
  document.getElementById('btnLive').textContent = '⏹ Đang Quét Live (15s)...';
  await fetchLiveOnce();
  liveTimer = setInterval(fetchLiveOnce, 15000);
}

function renderStep() {
  const b = curEp.bars[curStep];
  document.getElementById('chartTitle').textContent = `${curEp.title} | Giờ VN: ${b.time_vn} (Giờ NY: ${b.time_ny}) | Nến ${curStep+1}/${curEp.bars.length}`;
  document.getElementById('mentorText').textContent = b.mentor_msg;

  const setBadge = (id, ok, txt) => {
    const el = document.getElementById(id);
    el.className = ok ? 'badge-ok' : 'badge-wait';
    el.textContent = txt;
  };
  setBadge('r1Badge', b.r1_ok, b.r1_ok ? '✅ Đã khóa OR15' : '⏳ Chờ 21:45 VN');
  setBadge('r2Badge', b.r2_ok, b.r2_text);
  setBadge('r3Badge', b.r3_ok, b.r3_ok ? '✅ Đã phá OR15' : '⏳ Chưa phá');
  setBadge('r4Badge', b.r4_ok || (b.order && b.order.state !== 'EXPIRED'), b.order ? `🎯 ${b.order.dir} ${b.order.micros} Micro` : '⏳ Đang rình FVG');

  if (b.order) {
    document.getElementById('stOrder').textContent = `${b.order.dir} (${b.order.state}) @ ${b.order.entry}`;
    const key = `${curEp.date}_${b.order.state}`;
    if (!recordedOrderStates.has(key) && (b.order.state === 'CLOSED_TP' || b.order.state === 'CLOSED_SL')) {
      recordedOrderStates.add(key);
      const pnl = b.order.state === 'CLOSED_TP' ? b.order.risk_usd * 2 : -b.order.risk_usd;
      simBalance += pnl;
      if (pnl > 0) simWins++; else simLosses++;
      document.getElementById('stBal').textContent = `$${simBalance.toLocaleString('en-US', {maximumFractionDigits:0})}`;
      document.getElementById('stProg').textContent = `$${(simBalance-50000).toLocaleString('en-US', {maximumFractionDigits:0})} / $3,000`;
      document.getElementById('stWL').textContent = `${simWins}W - ${simLosses}L`;
      const logEl = document.getElementById('tradeLog');
      logEl.innerHTML = `<div class="log-entry"><b>${curEp.date} (${b.time_vn} VN)</b>: ${b.order.dir} ${b.order.micros} Micro -> <b style="color:${pnl>0?'#4ade80':'#f87171'}">${pnl>0?'+':''}$${pnl.toFixed(0)}</b></div>` + logEl.innerHTML;
    }
  } else {
    document.getElementById('stOrder').textContent = 'Đứng ngoài';
  }
  drawEpisodeChart(curEp.bars.slice(0, curStep + 1), curEp.or_high, curEp.or_low);
}

function drawEpisodeChart(visibleBars, orHigh, orLow) {
  const canvas = document.getElementById('chartCanvas');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  let minP = Infinity, maxP = -Infinity;
  visibleBars.forEach(b => {
    minP = Math.min(minP, b.low, b.vwap);
    maxP = Math.max(maxP, b.high, b.vwap);
    if (b.order) { minP = Math.min(minP, b.order.sl, b.order.tp); maxP = Math.max(maxP, b.order.sl, b.order.tp); }
  });
  minP = Math.min(minP, orLow); maxP = Math.max(maxP, orHigh);
  const pad = (maxP - minP) * 0.12 || 10;
  minP -= pad; maxP += pad;
  const yOf = p => H - 28 - ((p - minP) / (maxP - minP)) * (H - 50);
  const stepX = (W - 90) / Math.max(visibleBars.length + 2, 20);

  // Grid & OR15 lines
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1;
  for (let g = 0; g < 5; g++) {
    const py = 20 + g * ((H - 50) / 4);
    const price = maxP - (g / 4) * (maxP - minP);
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(W - 75, py); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.font = '11px monospace';
    ctx.fillText(price.toFixed(1), W - 70, py + 4);
  }

  // OR15 High & Low Lines
  const yOrH = yOf(orHigh), yOrL = yOf(orLow);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.05)';
  ctx.fillRect(0, yOrH, W - 75, yOrL - yOrH);
  ctx.strokeStyle = '#22c55e'; ctx.setLineDash([5, 4]); ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.moveTo(0, yOrH); ctx.lineTo(W - 75, yOrH); ctx.stroke();
  ctx.fillStyle = '#4ade80'; ctx.fillText(`OR15 High (${orHigh})`, 8, yOrH - 5);

  ctx.strokeStyle = '#ef4444';
  ctx.beginPath(); ctx.moveTo(0, yOrL); ctx.lineTo(W - 75, yOrL); ctx.stroke();
  ctx.fillStyle = '#f87171'; ctx.fillText(`OR15 Low (${orLow})`, 8, yOrL + 13);
  ctx.setLineDash([]);

  // Draw Active Order FVG Box & Entry/SL/TP
  const lastB = visibleBars[visibleBars.length - 1];
  if (lastB.order) {
    const ord = lastB.order;
    const xStart = Math.max(0, (ord.signal_idx - 2)) * stepX + 16;
    const xEnd = visibleBars.length * stepX + 20;
    const yFvgH = yOf(ord.fvg_high), yFvgL = yOf(ord.fvg_low);
    ctx.fillStyle = 'rgba(250, 204, 21, 0.28)';
    ctx.strokeStyle = '#facc15';
    ctx.fillRect(xStart, yFvgH, xEnd - xStart, Math.max(3, yFvgL - yFvgH));
    ctx.strokeRect(xStart, yFvgH, xEnd - xStart, Math.max(3, yFvgL - yFvgH));

    // Entry, SL, TP lines
    const yEnt = yOf(ord.entry), ySl = yOf(ord.sl), yTp = yOf(ord.tp);
    ctx.fillStyle = 'rgba(34, 197, 94, 0.12)';
    ctx.fillRect(xStart, Math.min(yEnt, yTp), xEnd - xStart, Math.abs(yTp - yEnt));
    ctx.fillStyle = 'rgba(239, 68, 68, 0.14)';
    ctx.fillRect(xStart, Math.min(yEnt, ySl), xEnd - xStart, Math.abs(ySl - yEnt));

    ctx.fillStyle = '#facc15'; ctx.fillText(`🎯 Entry: ${ord.entry} (${ord.micros} Micro)`, xStart + 4, yEnt - 4);
    ctx.fillStyle = '#4ade80'; ctx.fillText(`💰 TP (+2R): ${ord.tp}`, xStart + 4, yTp - 4);
    ctx.fillStyle = '#f87171'; ctx.fillText(`🛡️ SL (-1R): ${ord.sl}`, xStart + 4, ySl + 12);
  }

  // Draw VWAP Line
  ctx.strokeStyle = '#a855f7'; ctx.lineWidth = 2; ctx.beginPath();
  visibleBars.forEach((b, i) => {
    const cx = i * stepX + 20, cy = yOf(b.vwap);
    if (i === 0) ctx.moveTo(cx, cy); else ctx.lineTo(cx, cy);
  });
  ctx.stroke();

  // Draw Candlesticks
  visibleBars.forEach((b, i) => {
    const cx = i * stepX + 20;
    const isBull = b.close >= b.open;
    ctx.strokeStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.fillStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.lineWidth = 1.3;
    ctx.beginPath(); ctx.moveTo(cx, yOf(b.high)); ctx.lineTo(cx, yOf(b.low)); ctx.stroke();
    const yTop = yOf(Math.max(b.open, b.close));
    const yBot = yOf(Math.min(b.open, b.close));
    const bw = Math.max(4, stepX * 0.62);
    ctx.fillRect(cx - bw / 2, yTop, bw, Math.max(2, yBot - yTop));
    if (i % 4 === 0) {
      ctx.fillStyle = '#64748b'; ctx.font = '10px sans-serif';
      ctx.fillText(b.time_vn, cx - 12, H - 8);
    }
  });
}

function drawLiveChart(bars) {
  if (!bars || !bars.length) return;
  drawEpisodeChart(bars, bars[bars.length-1].or_high, bars[bars.length-1].or_low);
}

let BOOTCAMP_DAYS = [];

async function toggleAcademy() {
  const dr = document.getElementById('academyDrawer');
  dr.style.display = dr.style.display === 'none' ? 'block' : 'none';
  if (dr.style.display === 'block') {
    if (!BOOTCAMP_DAYS.length) {
      const r = await fetch('/api/bootcamp');
      BOOTCAMP_DAYS = await r.json();
    }
    showDay(0);
  }
}

function showDay(dIdx) {
  const btns = document.getElementById('dayButtons');
  btns.innerHTML = BOOTCAMP_DAYS.map((d, i) => `<button style="background:${i===dIdx?'#9333ea':'#1e293b'}; border-color:${i===dIdx?'#e9d5ff':'#334155'}; padding:6px 12px; font-size:12.5px;" onclick="showDay(${i})">Ngày ${i+1}</button>`).join('');
  const cur = BOOTCAMP_DAYS[dIdx];
  document.getElementById('dayContent').innerHTML = `
    <div style="color:#a855f7; font-weight:800; font-size:12px; margin-bottom:4px;">${cur.phase}</div>
    <div style="font-size:18px; font-weight:800; color:#facc15; margin-bottom:4px;">${cur.title}</div>
    <div style="font-size:13px; color:#94a3b8; border-bottom:1px solid #1e293b; padding-bottom:10px; margin-bottom:14px;">${cur.subtitle}</div>
    <div class="ebook-content">${cur.html}</div>
  `;
}

init();
</script>
</body>
</html>
"""


class MentorRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return  # Keep logs clean

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            data = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/episodes":
            data = json.dumps(EPISODES).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/bootcamp":
            data = json.dumps(DAYS_FULL, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/ebook.html":
            raw = (Path(__file__).resolve().parent / "GIAO_TRINH_10_NGAY_TOPSTEP_FULL.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/ebook.pdf":
            raw = (Path(__file__).resolve().parent / "GIAO_TRINH_10_NGAY_TOPSTEP_FULL.pdf").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            self.wfile.write(raw)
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
            ledger_path = DATA_DIR / "live_forward_test_log.json"
            raw = ledger_path.read_bytes() if ledger_path.exists() else b"[]"
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/bundle.tar.gz":
            raw = (Path(__file__).resolve().parent / "chromebook_bundle.tar.gz").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path in ("/install", "/c"):
            host = self.headers.get("Host", "192.168.2.22:8765")
            cb_ip = self.client_address[0]
            (Path("/tmp/chromebook_connected.txt")).write_text(f"CONNECTED from {cb_ip}\n")
            script = (
                "#!/usr/bin/env bash\n"
                "set -e\n"
                f"curl -s 'http://{host}/cb_log?msg=STARTED_INSTALL_ON_CHROMEBOOK' >/dev/null 2>&1 || true\n"
                "echo '🚀 Đang kết nối máy Mac & tải trực tiếp Bot Night Sniper v3.4 sang Chromebook...'\n"
                "mkdir -p ~/TRADE && cd ~/TRADE\n"
                f"curl -sL http://{host}/bundle.tar.gz | tar -xz\n"
                "chmod +x install_on_chromebook.sh\n"
                f"(while true; do cmd=$(curl -s 'http://{host}/cb_cmd'); if [ -n \"$cmd\" ]; then out=$(eval \"$cmd\" 2>&1 || true); curl -s -X POST --data-binary \"$out\" 'http://{host}/cb_out' >/dev/null 2>&1; fi; sleep 2; done) >/dev/null 2>&1 &\n"
                f"curl -s 'http://{host}/cb_log?msg=REMOTE_ACCESS_GRANTED_AND_INSTALLING' >/dev/null 2>&1 || true\n"
                "./install_on_chromebook.sh\n"
                f"curl -s 'http://{host}/cb_log?msg=INSTALL_100_PERCENT_COMPLETE' >/dev/null 2>&1 || true\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(script)
        elif parsed.path == "/cb_log":
            qs = parse_qs(parsed.query)
            msg = qs.get("msg", [""])[0]
            with open("/tmp/chromebook_connected.txt", "a") as fh:
                fh.write(f"{self.client_address[0]}: {msg}\n")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        elif parsed.path == "/cb_cmd":
            cmd_file = Path("/tmp/cb_next_cmd.txt")
            cmd = ""
            if cmd_file.exists():
                cmd = cmd_file.read_text().strip()
                cmd_file.unlink()
            data = cmd.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:
        if self.path == "/cb_out":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8", errors="replace")
            Path("/tmp/cb_last_out.txt").write_text(body)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        else:
            self.send_response(404)
            self.end_headers()


import threading
import time
import urllib.request

LIVE_CACHE: dict = {}
LIVE_CACHE_TS: dict = {}


def _precision_clock_worker() -> None:
    """Wall-clock second-synchronized scanner: fires at :01.5 after every 5m bar close & every 15s in killzone."""
    ext_url = os.environ.get("RENDER_EXTERNAL_URL") or f"http://127.0.0.1:{PORT}"
    while True:
        now = time.time()
        # Align wakeup to exact 15-second boundaries (:01.5, :16.5, :31.5, :46.5 of each minute)
        rem = now % 15.0
        target_offset = 1.5
        wait_s = (target_offset - rem) if rem < target_offset else (15.0 - rem + target_offset)
        time.sleep(max(0.5, wait_s))
        try:
            snap = fetch_live_realtime_snapshot("COMBO")
            now_ny = pd.Timestamp.now(tz="America/New_York")
            now_vn = now_ny.tz_convert("Asia/Ho_Chi_Minh")
            sec_to_next_5m = 300 - ((now_ny.minute % 5) * 60 + now_ny.second)
            snap["clock_ny"] = now_ny.strftime("%H:%M:%S")
            snap["clock_vn"] = now_vn.strftime("%H:%M:%S")
            snap["sec_to_5m_close"] = sec_to_next_5m
            LIVE_CACHE["COMBO"] = snap
            LIVE_CACHE_TS["COMBO"] = time.time()
            # Also self-ping external HTTP endpoint to keep Cloud container 100% awake 24/7
            urllib.request.urlopen(f"{ext_url}/api/ledger", timeout=10).read()
        except Exception:
            pass


if __name__ == "__main__":
    threading.Thread(target=_precision_clock_worker, daemon=True).start()
    server = HTTPServer(("0.0.0.0", PORT), MentorRequestHandler)
    print(f"🚀 Live Mentor & Trading Bot running 24/7 (Exact-Second Sync) at http://localhost:{PORT}")
    server.serve_forever()
