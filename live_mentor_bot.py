"""Topstep 50K Live Trading & Decision-Explainer Terminal — Night Trend Sniper v3.4 (Dual MNQ + MES).

Features:
1. Side-by-Side Live Charts for BOTH `MNQ (NAS100)` and `MES (US500)` simultaneously.
2. Beginner-friendly, jargon-free Vietnamese step-by-step explanation cards (no wall of text, no duplicate lines).
3. Dedicated Tab 2: Full Trade Journal & Trade Detail Inspector (click any trade to view its candlestick chart,
   exact entry/SL/BE/TP breakdown, timeline, and plain-Vietnamese explanation).
4. Exact-second CME candle-close synchronization (:01.5) & 24/7 Cloud keep-alive.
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
RECENT_HISTORY_CACHE: list[dict] = []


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


def _scan_day_session(day_df: pd.DataFrame, last_day, ticker: str, pt_val: float, short_sym: str, sym_label: str) -> dict:
    """Run v3.4 Night Sniper logic on a single trading day's 5m DataFrame and build structured beginner-friendly explanation."""
    or15 = day_df[(day_df["hhmm"] >= 930) & (day_df["hhmm"] <= 940)]
    or_locked = len(or15) >= 3 and int(day_df["hhmm"].iloc[-1]) >= 945
    or_h = float(or15["high"].max()) if len(or15) else float(day_df["high"].head(3).max())
    or_l = float(or15["low"].min()) if len(or15) else float(day_df["low"].head(3).min())

    highs = day_df["high"].to_numpy(dtype=float)
    lows = day_df["low"].to_numpy(dtype=float)
    closes = day_df["close"].to_numpy(dtype=float)
    atrs = day_df["atr"].to_numpy(dtype=float)
    atrs_slow = day_df["atr_slow"].to_numpy(dtype=float)
    vwaps = day_df["vwap"].to_numpy(dtype=float)
    e20 = day_df["ema_fast"].to_numpy(dtype=float)
    e60 = day_df["ema_slow"].to_numpy(dtype=float)
    e200 = day_df["ema200"].to_numpy(dtype=float)
    e600 = day_df["ema600"].to_numpy(dtype=float)
    hhmms = day_df["hhmm"].to_numpy(dtype=int)
    times_idx = day_df.index

    holiday_block = (last_day.month == 12 and last_day.day >= 12) or (last_day.month == 1 and last_day.day <= 18)

    active_order = None
    timeline_events: list[dict] = []

    for i in range(3, len(day_df)):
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
                    timeline_events.append({
                        "time_vn": t_vn_bar,
                        "tag": "HỦY LỆNH CHỜ",
                        "color": "#94a3b8",
                        "text": f"Quá 50 phút (10 cây nến) giá không quay lại mép hộp {active_order['entry']:,.2f} -> Bot tự động hủy lệnh chờ để không bị mua/bán đuổi.",
                    })
                elif (active_order["dir"] == "LONG" and l <= active_order["entry"]) or (active_order["dir"] == "SHORT" and h >= active_order["entry"]):
                    active_order["state"] = "OPEN"
                    active_order["fill_idx"] = i
                    active_order["fill_time_vn"] = t_vn_bar
                    timeline_events.append({
                        "time_vn": t_vn_bar,
                        "tag": "ĐÃ KHỚP LỆNH",
                        "color": "#38bdf8",
                        "text": f"Giá đã nhúng về đúng mép hộp {active_order['entry']:,.2f} và đón {active_order['micros']} hợp đồng Micro {short_sym}! Cắt lỗ khóa cứng ở {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}).",
                    })
            elif st == "OPEN":
                init_r = abs(active_order["entry"] - active_order["orig_sl"])
                be_offset = 1.25 if pt_val == 2.0 else 0.50
                if active_order["dir"] == "LONG":
                    if not active_order.get("be_moved") and (h - active_order["entry"]) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] + be_offset, 2)
                        active_order["be_moved"] = True
                        active_order["be_time_vn"] = t_vn_bar
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "KÉO SL HÒA VỐN",
                            "color": "#facc15",
                            "text": f"Giá tăng đạt mốc an toàn (+1.3R = {active_order['be_trig']:,.2f}) -> Bot tự dời điểm Cắt lỗ lên {active_order['sl']:,.2f} (bằng giá vào + bù phí). Lệnh này từ giờ KHÔNG THỂ THUA!",
                        })
                    if l <= active_order["sl"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(active_order["micros"] * (be_offset * pt_val - 2.20), 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "THOÁT HÒA VỐN",
                                "color": "#facc15",
                                "text": f"Giá quay đầu chạm vạch bảo vệ Hòa vốn tại {active_order['sl']:,.2f}. Giữ nguyên 100% tiền vốn (+${active_order['realized_usd']:.0f})!",
                            })
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "CẮT LỖ (-1R)",
                                "color": "#ef4444",
                                "text": f"Giá đi ngược chạm điểm Cắt lỗ {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Kích hoạt cầu chì 1-Loss Stop: Dừng nghỉ hoàn toàn đêm nay, không cố gỡ!",
                            })
                    elif h >= active_order["tp"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["state"] = "CLOSED_TP"
                        active_order["realized_usd"] = round(active_order["risk_usd"] * 2.0 - active_order["micros"] * 2.20, 2)
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "CHỐT LỜI (+2R)",
                            "color": "#22c55e",
                            "text": f"Giá chạm đích Chốt lời {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD và nghỉ ngơi!",
                        })
                else:
                    if not active_order.get("be_moved") and (active_order["entry"] - l) >= 1.3 * init_r:
                        active_order["sl"] = round(active_order["entry"] - be_offset, 2)
                        active_order["be_moved"] = True
                        active_order["be_time_vn"] = t_vn_bar
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "KÉO SL HÒA VỐN",
                            "color": "#facc15",
                            "text": f"Giá giảm đạt mốc an toàn (+1.3R = {active_order['be_trig']:,.2f}) -> Bot tự dời điểm Cắt lỗ xuống {active_order['sl']:,.2f}. Lệnh này KHÔNG THỂ THUA!",
                        })
                    if h >= active_order["sl"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(active_order["micros"] * (be_offset * pt_val - 2.20), 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "THOÁT HÒA VỐN",
                                "color": "#facc15",
                                "text": f"Giá bật lên chạm vạch Hòa vốn tại {active_order['sl']:,.2f}. Giữ nguyên 100% vốn (+${active_order['realized_usd']:.0f})!",
                            })
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "CẮT LỖ (-1R)",
                                "color": "#ef4444",
                                "text": f"Giá chạm Cắt lỗ {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Kích hoạt cầu chì 1-Loss Stop: Nghỉ hết đêm nay!",
                            })
                    elif l <= active_order["tp"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["state"] = "CLOSED_TP"
                        active_order["realized_usd"] = round(active_order["risk_usd"] * 2.0 - active_order["micros"] * 2.20, 2)
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "CHỐT LỜI (+2R)",
                            "color": "#22c55e",
                            "text": f"Giá sập chạm đích Chốt lời {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD!",
                        })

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
                            "micros": micros, "risk_usd": r_usd, "r_pts": round(r_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ MUA",
                            "color": "#facc15",
                            "text": f"Đủ 4 điều kiện Tăng! Giá bứt phá qua đỉnh mở cửa ({or_h:,.2f}) quá mạnh, tạo vùng trống FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. Bot đặt lệnh chờ MUA (BUY LIMIT) {micros} Micro tại {ent:,.2f}.",
                        })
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
                            "micros": micros, "risk_usd": r_usd, "r_pts": round(r_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ BÁN",
                            "color": "#facc15",
                            "text": f"Đủ 4 điều kiện Giảm! Giá sập thủng đáy mở cửa ({or_l:,.2f}) mạnh, tạo vùng trống FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. Bot đặt lệnh chờ BÁN (SELL LIMIT) {micros} Micro tại {ent:,.2f}.",
                        })

    last = day_df.iloc[-1]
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

    bars_out = []
    for idx_b, (ts, row) in enumerate(day_df.iterrows()):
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

    r1_ok = bool(or_locked or "BTC" in ticker)
    r2_ok = bull or bear
    if bull:
        r2_txt = "XU HƯỚNG TĂNG (Chỉ canh Mua)"
        r2_explain = "4 đường xu hướng ngắn & dài hạn đều hướng lên -> Dòng tiền lớn đang đẩy giá tăng."
    elif bear:
        r2_txt = "XU HƯỚNG GIẢM (Chỉ canh Bán)"
        r2_explain = "4 đường xu hướng ngắn & dài hạn đều cắm xuống -> Áp lực bán đang áp đảo."
    else:
        r2_txt = "ĐANG GIẰNG CO (Đứng ngoài)"
        r2_explain = "Xu hướng ngắn hạn và dài hạn đang đánh nhau (ngược chiều) -> Cấm vào lệnh để tránh bị quét 2 đầu."

    r3_ok = (bull and c > or_h and c > vwap) or (bear and c < or_l and c < vwap)
    if c >= or_l and c <= or_h:
        r3_txt = "Đang kẹt trong hộp mở cửa"
        r3_explain = f"Giá ({c:,.2f}) vẫn nằm kẹt giữa Đáy ({or_l:,.2f}) và Đỉnh ({or_h:,.2f}) của 15 phút đầu phiên -> Vùng đi ngang, ngồi im!"
    elif r3_ok:
        r3_txt = "Đã bứt phá khỏi hộp mở cửa"
        r3_explain = f"Giá ({c:,.2f}) đã vượt ra ngoài ranh giới mở cửa ({or_h if bull else or_l:,.2f}) và nằm cùng phía với đường giá trung bình cá mập VWAP ({vwap:,.2f})."
    else:
        r3_txt = "Chưa đồng pha với đường VWAP"
        r3_explain = f"Giá ({c:,.2f}) chưa vượt ranh giới mở cửa cùng chiều với xu hướng chính và đường VWAP ({vwap:,.2f})."

    if active_order is not None:
        st_map = {
            "PENDING": f"Đang treo lệnh chờ {active_order['dir']} LIMIT ({active_order['micros']} Micro) tại {active_order['entry']:,.2f}",
            "OPEN": f"Đang giữ lệnh {active_order['dir']} ({active_order['micros']} Micro) từ {active_order['entry']:,.2f} | Lãi/lỗ: {active_order['floating_usd']:+.0f} USD",
            "CLOSED_TP": f"Đã Chốt lời thành công (+2R = +${active_order['realized_usd']:.0f} USD) tại {active_order['tp']:,.2f}",
            "BREAKEVEN": f"Đã thoát Hòa vốn an toàn (+${active_order['realized_usd']:.0f} USD) tại {active_order['sl']:,.2f}",
            "CLOSED_SL": f"Đã Cắt lỗ đúng kỷ luật (-1R = -${active_order['risk_usd']:.0f} USD) tại {active_order['sl']:,.2f}",
            "EXPIRED": "Lệnh chờ quá 50 phút không khớp -> Đã tự hủy an toàn",
        }
        summary_headline = st_map.get(active_order["state"], active_order["state"])
    else:
        if not r2_ok:
            summary_headline = "ĐỨNG NGOÀI: Xu hướng đang giằng co (ngắn hạn ngược dài hạn), bot khóa cò bảo vệ tiền."
        elif not r3_ok:
            summary_headline = f"ĐANG RÌNH: Chờ giá phá hẳn khỏi vùng mở cửa [{or_l:,.2f} – {or_h:,.2f}]."
        else:
            summary_headline = "SẴN SÀNG BÓP CÒ: Đã đúng xu hướng & phá vùng mở cửa, đang chờ nến tạo hộp trống FVG để đặt lệnh Limit."

    return {
        "date": str(last_day),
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
        "r2_explain": r2_explain,
        "r3_ok": r3_ok,
        "r3_text": r3_txt,
        "r3_explain": r3_explain,
        "summary_headline": summary_headline,
        "order": active_order,
        "timeline": timeline_events,
        "bars": bars_out,
    }


def fetch_dual_live_and_journal() -> dict:
    """Fetch last 7 days of 5m CME bars for BOTH NQ=F (MNQ) and ES=F (MES), build live dual view + detailed trade journal."""
    results_by_sym = {}
    all_journal_trades: list[dict] = []

    for ticker, pt_val, short_sym, sym_label in [
        ("NQ=F", 2.0, "MNQ", "MNQ (NAS100 - Nasdaq 100)"),
        ("ES=F", 5.0, "MES", "MES (US500 - S&P 500)"),
    ]:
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

        days = sorted(df_all["date_ny"].unique())
        for d_idx, d_val in enumerate(days):
            day_df = df_all[df_all["date_ny"] == d_val].tail(80)
            if len(day_df) < 15:
                continue
            scanned = _scan_day_session(day_df, d_val, ticker, pt_val, short_sym, sym_label)
            if d_idx == len(days) - 1:
                results_by_sym[short_sym] = scanned
            if scanned["order"] is not None:
                ord_info = scanned["order"]
                trade_id = f"{d_val}_{short_sym}_{ord_info['dir']}_{ord_info['entry']}"
                all_journal_trades.append({
                    "id": trade_id,
                    "is_latest_session": (d_idx == len(days) - 1),
                    "date": str(d_val),
                    "sym": short_sym,
                    "sym_label": sym_label,
                    "or_high": scanned["or_high"],
                    "or_low": scanned["or_low"],
                    "r2_text": scanned["r2_text"],
                    "r2_explain": scanned["r2_explain"],
                    "r3_explain": scanned["r3_explain"],
                    "order": ord_info,
                    "timeline": scanned["timeline"],
                    "bars": scanned["bars"],
                })

    # Sort journal trades chronologically (newest first)
    all_journal_trades.sort(key=lambda x: (x["date"], x["order"].get("signal_time_vn", "")), reverse=True)

    # Save to persistent ledger file as well
    try:
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        compact_ledger = [
            {
                "id": t["id"],
                "date": t["date"],
                "sym": t["sym"],
                "sym_label": t["sym_label"],
                **t["order"],
            }
            for t in all_journal_trades
        ]
        LEDGER_PATH.write_text(json.dumps(compact_ledger, indent=2))
    except Exception:
        pass

    mnq_live = results_by_sym.get("MNQ")
    mes_live = results_by_sym.get("MES")

    return {
        "mnq": mnq_live,
        "mes": mes_live,
        "journal": all_journal_trades,
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Topstep 50K Live Bot v3.4 — Song Sát MNQ (NAS100) & MES (US500)</title>
<style>
  :root { --bg: #060a12; --card: #0f172a; --card2: #090e1a; --border: #1e293b; --text: #f8fafc; --muted: #94a3b8; --green: #22c55e; --red: #ef4444; --blue: #38bdf8; --gold: #facc15; --purple: #a855f7; }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg); color: var(--text); padding: 12px; }

  /* Header & Tabs */
  .top-bar { background: linear-gradient(90deg, #0f172a, #172554); border: 1px solid #334155; padding: 12px 16px; border-radius: 10px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
  .brand { display: flex; align-items: center; gap: 10px; }
  .pulse-dot { width: 11px; height: 11px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px var(--green); animation: pulse 1.4s infinite; }
  @keyframes pulse { 0% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(1.25); } 100% { opacity: 1; transform: scale(1); } }
  .brand h1 { font-size: 16px; color: #fff; font-weight: 800; }
  .clock-pill { background: #060a12; border: 1px solid #38bdf8; padding: 6px 12px; border-radius: 7px; font-family: monospace; font-size: 12.5px; color: #fef08a; font-weight: 700; }

  .nav-tabs { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; align-items: center; justify-content: space-between; }
  .tab-group { display: flex; gap: 8px; flex-wrap: wrap; }
  .tab-btn { background: #0f172a; color: var(--muted); border: 1px solid #334155; padding: 9px 16px; border-radius: 8px; cursor: pointer; font-size: 13.5px; font-weight: 800; transition: 0.15s; }
  .tab-btn.active { background: #0284c7; color: #fff; border-color: #38bdf8; box-shadow: 0 0 12px rgba(56,189,248,0.3); }
  .glossary-btn { background: #1e1b4b; color: #e9d5ff; border: 1px solid #a855f7; padding: 8px 13px; border-radius: 8px; cursor: pointer; font-size: 12.5px; font-weight: 700; }

  /* Beginner Glossary Drawer */
  .glossary-box { display: none; background: #111827; border: 1px solid #a855f7; border-radius: 10px; padding: 14px; margin-bottom: 12px; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; }
  .g-item { background: #090e1a; padding: 10px 12px; border-radius: 8px; border-left: 3px solid var(--purple); font-size: 12.5px; line-height: 1.45; }
  .g-item b { color: var(--gold); display: block; margin-bottom: 3px; font-size: 13px; }

  /* Top Account Summary Bar */
  .acct-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); gap: 10px; margin-bottom: 12px; }
  .acct-card { background: var(--card); border: 1px solid var(--border); padding: 10px 14px; border-radius: 9px; }
  .acct-card .lbl { font-size: 11.5px; color: var(--muted); }
  .acct-card .val { font-size: 17px; font-weight: 800; margin-top: 3px; font-family: monospace; }

  /* Dual Chart Grid (MNQ Left + MES Right) */
  .dual-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 1100px) { .dual-grid { grid-template-columns: 1fr; } }
  .sym-panel { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 13px; display: flex; flex-direction: column; gap: 10px; }
  .sym-header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; padding-bottom: 8px; flex-wrap: wrap; gap: 6px; }
  .sym-title { font-size: 15px; font-weight: 800; color: var(--blue); }
  .sym-price-badge { font-family: monospace; font-size: 15px; font-weight: 800; background: #060a12; padding: 4px 10px; border-radius: 6px; border: 1px solid #334155; }
  canvas.sym-canvas { width: 100%; height: 350px; display: block; background: #050811; border-radius: 8px; border: 1px solid #1e293b; }

  /* Plain-Vietnamese 4-Step Explanation Cards */
  .headline-banner { background: #090e1a; border-left: 4px solid var(--gold); padding: 9px 12px; border-radius: 7px; font-size: 13.5px; font-weight: 700; color: #fef08a; }
  .steps-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 600px) { .steps-grid { grid-template-columns: 1fr; } }
  .step-card { background: #090e1a; border: 1px solid #1e293b; border-radius: 8px; padding: 9px 11px; font-size: 12.5px; line-height: 1.45; }
  .step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; font-weight: 800; font-size: 12px; color: var(--blue); }
  .pill-ok { background: rgba(34,197,94,0.18); color: #4ade80; padding: 2px 7px; border-radius: 4px; font-size: 11px; }
  .pill-wait { background: rgba(245,158,11,0.18); color: #fbbf24; padding: 2px 7px; border-radius: 4px; font-size: 11px; }

  /* Timeline events inside panel */
  .timeline-box { background: #090e1a; border: 1px solid #1e293b; border-radius: 8px; padding: 9px 11px; display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; }
  .tl-row { display: flex; gap: 8px; align-items: flex-start; line-height: 1.4; }
  .tl-tag { font-size: 10.5px; font-weight: 800; padding: 2px 6px; border-radius: 4px; white-space: nowrap; color: #000; }

  /* TAB 2: Dedicated Trade Journal & Detail Inspector */
  .journal-layout { display: none; grid-template-columns: 440px 1fr; gap: 12px; }
  @media (max-width: 1000px) { .journal-layout { grid-template-columns: 1fr; } }
  .j-list-card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 13px; max-height: 740px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
  .j-item { background: #090e1a; border: 1px solid #1e293b; border-radius: 8px; padding: 10px 12px; cursor: pointer; transition: 0.15s; }
  .j-item:hover, .j-item.active { border-color: var(--blue); background: #0f1f38; }
  .j-detail-card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
  canvas.detail-canvas { width: 100%; height: 390px; display: block; background: #050811; border-radius: 8px; border: 1px solid #1e293b; }
  .detail-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; }
  .dm-box { background: #090e1a; padding: 8px 10px; border-radius: 7px; border: 1px solid #1e293b; font-size: 12px; }
  .dm-box b { display: block; font-size: 14.5px; margin-top: 2px; font-family: monospace; }
</style>
</head>
<body>

  <div class="top-bar">
    <div class="brand">
      <div class="pulse-dot"></div>
      <div>
        <h1>TRẠM BOT LIVE TRADE TOPSTEP 50K — v3.4 SONG SÁT MNQ (NAS100) & MES (US500)</h1>
        <div style="font-size:11.5px; color:#cbd5e1; margin-top:2px;">Tự động quét cả 2 mã theo giờ đóng nến sàn CME (:01s) & giải thích dễ hiểu từng bước</div>
      </div>
    </div>
    <div class="clock-pill" id="liveWallClock">Đang đồng bộ đồng hồ sàn CME...</div>
  </div>

  <!-- Navigation Tabs & Beginner Glossary Toggle -->
  <div class="nav-tabs">
    <div class="tab-group">
      <button class="tab-btn active" id="tabBtnLive" onclick="switchTab('LIVE')">📡 TAB 1: BIỂU ĐỒ LIVE 2 MÃ SONG SONG (MNQ & MES)</button>
      <button class="tab-btn" id="tabBtnJournal" onclick="switchTab('JOURNAL')">📜 TAB 2: NHẬT KÝ & MỔ XẺ CHI TIẾT TỪNG LỆNH (<span id="journalCountBadge">0</span>)</button>
    </div>
    <div style="display:flex; gap:8px;">
      <button class="glossary-btn" onclick="toggleGlossary()">💡 Giải Thích Thuật Ngữ Cho Người Mới (30s đọc hiểu ngay)</button>
      <button class="tab-btn" style="background:#059669; color:#fff; border-color:#34d399; padding:8px 13px;" onclick="refreshAll()">🔄 Cập Nhật Ngay</button>
    </div>
  </div>

  <!-- Beginner Glossary Drawer -->
  <div class="glossary-box" id="glossaryDrawer">
    <div class="g-item">
      <b>1. MNQ (NAS100) & MES (US500) là gì?</b>
      • <b>MNQ (NAS100)</b> là chỉ số 100 công ty công nghệ lớn nhất Mỹ (Apple, Nvidia...). Mỗi 1 điểm nhảy = <b>$2 USD / 1 Micro</b>.<br>
      • <b>MES (US500)</b> là chỉ số 500 công ty lớn nhất Mỹ (S&P 500). Mỗi 1 điểm nhảy = <b>$5 USD / 1 Micro</b>.
    </div>
    <div class="g-item">
      <b>2. Vùng mở cửa OR15 (21:30 - 21:45 VN) là gì?</b>
      Là Đỉnh cao nhất (vạch xanh) và Đáy thấp nhất (vạch đỏ) trong 15 phút đầu tiên khi chứng khoán Mỹ mở cửa. Giá còn nằm kẹt ở giữa là vùng nhiễu -> <b>Ngồi im không đánh!</b>
    </div>
    <div class="g-item">
      <b>3. Đường VWAP (Màu tím) & EMA là gì?</b>
      Là mức giá trung bình có tính khối lượng của các quỹ lớn trong ngày. Giá nằm <b>trên đường tím VWAP + EMA hướng lên</b> nghĩa là phe Mua đang làm chủ -> Chỉ tìm kèo Mua (Long).
    </div>
    <div class="g-item">
      <b>4. Hộp vàng FVG & Lệnh chờ Limit là gì?</b>
      Khi giá tăng/giảm quá mạnh sẽ để lại một khoảng trống trên biểu đồ gọi là <b>Hộp FVG</b>. Bot không bao giờ mua đuổi ở đỉnh, mà đặt sẵn lệnh chờ (<b>Limit</b>) ở mép hộp vàng đợi giá hồi về đón!
    </div>
    <div class="g-item">
      <b>5. Khiên Hòa Vốn (+1.3R) & Chốt lời (+2R) là gì?</b>
      Mỗi lệnh rủi ro tối đa <b>-$300 (-1R)</b> để ăn <b>+$600 (+2R)</b>. Khi giá đi được 2/3 quãng đường (<b>+1.3R</b>), bot tự kéo điểm Cắt lỗ về bằng giá vào lệnh -> Từ lúc đó lệnh <b>bất tử, không thể thua!</b>
    </div>
  </div>

  <!-- Top Account Summary Strip -->
  <div class="acct-strip">
    <div class="acct-card"><div class="lbl">Số Dư Tài Khoản Topstep 50K</div><div class="val" id="stBal" style="color:var(--green);">$50,000</div></div>
    <div class="acct-card"><div class="lbl">Tiến Độ Thi Đậu Quỹ (+$3,000)</div><div class="val" id="stProg">$0 / $3,000</div></div>
    <div class="acct-card"><div class="lbl">Đệm An Toàn Chống Cháy (-$2,000)</div><div class="val" id="stDd" style="color:var(--blue);">$2,000 còn lại</div></div>
    <div class="acct-card"><div class="lbl">Thống Kê Lệnh (5 Ngày Gần Nhất)</div><div class="val" id="stWL">0 Thắng - 0 Hòa - 0 Thua</div></div>
  </div>

  <!-- ==================== TAB 1: SIDE-BY-SIDE LIVE CHARTS (MNQ + MES) ==================== -->
  <div class="dual-grid" id="liveTabView">
    <!-- LEFT: MNQ (NAS100) -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title">📈 BIỂU ĐỒ 1: MNQ (NAS100 — Chỉ số Nasdaq 100)</span>
        <span class="sym-price-badge" id="mnqPriceBadge">--</span>
      </div>
      <div class="headline-banner" id="mnqHeadline">Đang tải dữ liệu MNQ (NAS100)...</div>
      <canvas class="sym-canvas" id="mnqCanvas" width="680" height="350"></canvas>
      <div class="steps-grid" id="mnqStepsGrid"></div>
      <div class="timeline-box" id="mnqTimeline"></div>
    </div>

    <!-- RIGHT: MES (US500) -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title">📊 BIỂU ĐỒ 2: MES (US500 — Chỉ số S&P 500)</span>
        <span class="sym-price-badge" id="mesPriceBadge">--</span>
      </div>
      <div class="headline-banner" id="mesHeadline">Đang tải dữ liệu MES (US500)...</div>
      <canvas class="sym-canvas" id="mesCanvas" width="680" height="350"></canvas>
      <div class="steps-grid" id="mesStepsGrid"></div>
      <div class="timeline-box" id="mesTimeline"></div>
    </div>
  </div>

  <!-- ==================== TAB 2: DEDICATED TRADE JOURNAL & DETAIL INSPECTOR ==================== -->
  <div class="journal-layout" id="journalTabView">
    <div class="j-list-card">
      <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1e293b; padding-bottom:8px;">
        <h3 style="font-size:14px; color:var(--gold);">📜 DANH SÁCH LỆNH ĐÃ BẮT (MNQ & MES)</h3>
        <select id="journalFilterSym" onchange="renderJournalList()" style="background:#1e293b; color:#fff; border:1px solid #334155; padding:4px 8px; border-radius:6px; font-size:12px;">
          <option value="ALL">Tất cả mã (MNQ + MES)</option>
          <option value="MNQ">Chỉ MNQ (NAS100)</option>
          <option value="MES">Chỉ MES (US500)</option>
        </select>
      </div>
      <div style="font-size:12px; color:var(--muted);">👉 Bấm vào bất kỳ lệnh nào bên dưới để xem biểu đồ phóng to & giải thích chi tiết từng phút bên phải:</div>
      <div id="journalItemsContainer" style="display:flex; flex-direction:column; gap:8px;"></div>
    </div>

    <div class="j-detail-card">
      <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1e293b; padding-bottom:8px; flex-wrap:wrap; gap:6px;">
        <h3 id="detailTitle" style="font-size:15px; color:var(--blue);">🔍 CHI TIẾT LỆNH: Chọn 1 lệnh bên trái</h3>
        <span id="detailStateBadge" class="pill-ok">--</span>
      </div>
      <div class="detail-metrics" id="detailMetricsGrid"></div>
      <canvas class="detail-canvas" id="detailCanvas" width="820" height="390"></canvas>
      <div class="timeline-box" id="detailTimelineBox"></div>
    </div>
  </div>

<script>
let JOURNAL_DATA = [];
let selectedJournalIdx = 0;

function toggleGlossary() {
  const el = document.getElementById('glossaryDrawer');
  el.style.display = (el.style.display === 'grid') ? 'none' : 'grid';
}

function switchTab(tab) {
  const isLive = (tab === 'LIVE');
  document.getElementById('liveTabView').style.display = isLive ? 'grid' : 'none';
  document.getElementById('journalTabView').style.display = isLive ? 'none' : 'grid';
  document.getElementById('tabBtnLive').className = isLive ? 'tab-btn active' : 'tab-btn';
  document.getElementById('tabBtnJournal').className = (!isLive) ? 'tab-btn active' : 'tab-btn';
  if (!isLive && JOURNAL_DATA.length) {
    selectJournalTrade(selectedJournalIdx);
  }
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
      el.textContent = `🕒 Giờ VN: ${vnStr} | Giờ Mỹ: ${nyStr} | ⏱ Đóng nến 5m sau: ${mm}:${ss}s`;
    }
  }, 1000);
}

function renderSymbolPanel(prefix, snap) {
  if (!snap) return;
  document.getElementById(prefix + 'PriceBadge').textContent = `Giá: ${snap.price.toLocaleString('en-US', {minimumFractionDigits:2})} | VWAP: ${snap.vwap.toLocaleString('en-US', {minimumFractionDigits:1})}`;
  document.getElementById(prefix + 'Headline').textContent = `🤖 Tóm tắt trạng thái: ${snap.summary_headline}`;
  drawCandlestickChart(prefix + 'Canvas', snap.bars);

  const ord = snap.order;
  const step4Html = ord
    ? `Đã bắt được hộp trống FVG <b>[${ord.fvg_low} – ${ord.fvg_high}]</b> lúc ${ord.signal_time_vn} VN.<br>👉 Đặt <b>${ord.dir} LIMIT ${ord.micros} Micro</b> tại <b>${ord.entry}</b> | Cắt lỗ: <b style="color:#f87171">${ord.sl} (-$${ord.risk_usd.toFixed(0)})</b> | Hòa vốn: <b style="color:#facc15">${ord.be_trig}</b> | Chốt lời: <b style="color:#4ade80">${ord.tp} (+$${(ord.risk_usd*2).toFixed(0)})</b>.`
    : `Độ biến động nến hiện tại = <b>${snap.vol_ratio}x</b> trung bình ngày. Chưa có hộp trống FVG nào đạt chuẩn để đặt lệnh chờ Limit.`;

  document.getElementById(prefix + 'StepsGrid').innerHTML = `
    <div class="step-card">
      <div class="step-head"><span>BƯỚC 1: KHUNG MỞ CỬA (OR15)</span><span class="${snap.r1_ok?'pill-ok':'pill-wait'}">${snap.r1_ok?'Đã khóa':'Đang đo'}</span></div>
      Đỉnh mở cửa: <b style="color:#4ade80">${snap.or_high}</b> | Đáy mở cửa: <b style="color:#f87171">${snap.or_low}</b>.<br>
      <span style="color:#94a3b8; font-size:11.5px;">(Ranh giới 15 phút đầu phiên Mỹ 21:30–21:45 VN)</span>
    </div>
    <div class="step-card">
      <div class="step-head"><span>BƯỚC 2: DÒNG TIỀN LỚN (EMA)</span><span class="${snap.r2_ok?'pill-ok':'pill-wait'}">${snap.r2_text}</span></div>
      ${snap.r2_explain}
    </div>
    <div class="step-card">
      <div class="step-head"><span>BƯỚC 3: VỊ TRÍ GIÁ & VWAP</span><span class="${snap.r3_ok?'pill-ok':'pill-wait'}">${snap.r3_txt}</span></div>
      ${snap.r3_explain}
    </div>
    <div class="step-card">
      <div class="step-head"><span>BƯỚC 4: HỘP ĐÓN LỆNH (FVG LIMIT)</span><span class="${ord?'pill-ok':'pill-wait'}">${ord ? ord.state : 'Đang rình'}</span></div>
      ${step4Html}
    </div>
  `;

  const tlEl = document.getElementById(prefix + 'Timeline');
  if (snap.timeline && snap.timeline.length) {
    tlEl.innerHTML = `<div style="font-size:11.5px; font-weight:800; color:var(--gold);">⏱ NHẬT KÝ DIỄN BIẾN TRONG PHIÊN CỦA ${snap.short_sym}:</div>` +
      snap.timeline.map(ev => `
        <div class="tl-row">
          <span class="tl-tag" style="background:${ev.color}">${ev.time_vn} VN • ${ev.tag}</span>
          <span>${ev.text}</span>
        </div>
      `).join('');
  } else {
    tlEl.innerHTML = `<div style="font-size:12px; color:var(--muted);">⏱ <b>Diễn biến trong phiên:</b> Phiên này ${snap.short_sym} chưa xuất hiện hộp FVG đạt đủ 4 điều kiện nên bot đứng ngoài bảo toàn 100% vốn.</div>`;
  }
}

function renderJournalList() {
  const filterSym = document.getElementById('journalFilterSym').value;
  const container = document.getElementById('journalItemsContainer');
  const filtered = JOURNAL_DATA.map((item, idx) => ({item, idx})).filter(x => filterSym === 'ALL' || x.item.sym === filterSym);

  if (!filtered.length) {
    container.innerHTML = `<div style="color:var(--muted); font-size:13px;">Chưa có lệnh nào khớp bộ lọc.</div>`;
    return;
  }

  container.innerHTML = filtered.map(({item, idx}) => {
    const o = item.order;
    const isSel = (idx === selectedJournalIdx);
    let badgeColor = '#facc15', statusTxt = o.state;
    if (o.state === 'CLOSED_TP') { badgeColor = '#4ade80'; statusTxt = `THẮNG +2R (+$${o.realized_usd.toFixed(0)})`; }
    else if (o.state === 'BREAKEVEN') { badgeColor = '#fde047'; statusTxt = `HÒA VỐN (+$${o.realized_usd.toFixed(0)})`; }
    else if (o.state === 'CLOSED_SL') { badgeColor = '#f87171'; statusTxt = `CẮT LỖ -1R (${o.realized_usd.toFixed(0)}$)`; }
    else if (o.state === 'OPEN') { badgeColor = '#38bdf8'; statusTxt = `ĐANG CHẠY (${(o.floating_usd||0)>=0?'+':''}$${(o.floating_usd||0).toFixed(0)})`; }

    return `
      <div class="j-item ${isSel?'active':''}" onclick="selectJournalTrade(${idx})">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
          <b style="font-size:13.5px; color:#fff;">${item.date} (${o.signal_time_vn} VN) — ${item.sym} ${o.dir} ${o.micros} Micro</b>
          <span style="font-size:11.5px; font-weight:800; color:${badgeColor};">${statusTxt}</span>
        </div>
        <div style="font-size:12px; color:var(--muted);">
          Giá đặt Limit: <b style="color:#e2e8f0">${o.entry}</b> | Cắt lỗ: <b style="color:#f87171">${o.sl}</b> | Chốt lời: <b style="color:#4ade80">${o.tp}</b>
        </div>
      </div>
    `;
  }).join('');
}

function selectJournalTrade(idx) {
  selectedJournalIdx = idx;
  renderJournalList();
  const item = JOURNAL_DATA[idx];
  if (!item) return;
  const o = item.order;

  document.getElementById('detailTitle').textContent = `🔍 HỒ SƠ CHI TIẾT LỆNH: ${item.sym_label} — Ngày ${item.date} (Báo kèo lúc ${o.signal_time_vn} VN)`;
  document.getElementById('detailStateBadge').textContent = o.state;

  const pnlVal = o.state === 'OPEN' ? (o.floating_usd || 0) : (o.realized_usd || 0);
  document.getElementById('detailMetricsGrid').innerHTML = `
    <div class="dm-box"><span>Chiều & Khối lượng</span><b style="color:var(--blue)">${o.dir} ${o.micros} Micro</b></div>
    <div class="dm-box"><span>Giá Vào Limit (Mép FVG)</span><b style="color:#fff">${o.entry}</b></div>
    <div class="dm-box"><span>Cắt Lỗ Ban Đầu (-1R)</span><b style="color:#f87171">${o.orig_sl} (-$${o.risk_usd.toFixed(0)})</b></div>
    <div class="dm-box"><span>Mốc Kéo Hòa Vốn (+1.3R)</span><b style="color:#facc15">${o.be_trig}</b></div>
    <div class="dm-box"><span>Đích Chốt Lời (+2.0R)</span><b style="color:#4ade80">${o.tp} (+$${(o.risk_usd*2).toFixed(0)})</b></div>
    <div class="dm-box"><span>Kết Quả Tiền Thực Tế</span><b style="color:${pnlVal>=0?'#4ade80':'#f87171'}">${pnlVal>=0?'+':''}$${pnlVal.toFixed(0)} USD</b></div>
  `;

  drawCandlestickChart('detailCanvas', item.bars);

  document.getElementById('detailTimelineBox').innerHTML = `
    <div style="font-size:12.5px; font-weight:800; color:var(--gold); margin-bottom:4px;">📖 GIẢI THÍCH TỪNG BƯỚC VÌ SAO BOT VÀO LỆNH NÀY & DIỄN BIẾN TỪNG PHÚT:</div>
    <div style="font-size:12.5px; color:#cbd5e1; margin-bottom:6px;">
      • <b>Bối cảnh phiên (${item.date}):</b> Hộp mở cửa 15 phút đầu phiên (OR15) khóa tại Đáy <b>${item.or_low}</b> – Đỉnh <b>${item.or_high}</b>. ${item.r2_explain}<br>
      • <b>Công thức tính khối lượng:</b> Khoảng cách từ điểm vào (${o.entry}) đến Cắt lỗ (${o.orig_sl}) là <b>${o.r_pts} điểm</b>. Với ngân sách rủi ro tối đa $300/lệnh, bot tự động chia ra đúng <b>${o.micros} hợp đồng Micro</b> (rủi ro thực tế = -$${o.risk_usd.toFixed(0)}).
    </div>
    ${item.timeline.map(ev => `
      <div class="tl-row">
        <span class="tl-tag" style="background:${ev.color}">${ev.time_vn} VN • ${ev.tag}</span>
        <span>${ev.text}</span>
      </div>
    `).join('')}
  `;
}

function drawCandlestickChart(canvasId, visibleBars) {
  if (!visibleBars || !visibleBars.length) return;
  const orHigh = visibleBars[visibleBars.length - 1].or_high;
  const orLow = visibleBars[visibleBars.length - 1].or_low;
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  let minP = Infinity, maxP = -Infinity;
  visibleBars.forEach(b => {
    minP = Math.min(minP, b.low);
    maxP = Math.max(maxP, b.high);
    if (b.order) { minP = Math.min(minP, b.order.sl, b.order.tp); maxP = Math.max(maxP, b.order.sl, b.order.tp); }
  });
  minP = Math.min(minP, orLow); maxP = Math.max(maxP, orHigh);
  const pad = (maxP - minP) * 0.12 || 10;
  minP -= pad; maxP += pad;
  const yOf = p => H - 26 - ((p - minP) / (maxP - minP)) * (H - 46);
  const stepX = (W - 88) / Math.max(visibleBars.length + 2, 18);

  // Price grid
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1;
  for (let g = 0; g < 5; g++) {
    const py = 18 + g * ((H - 46) / 4);
    const price = maxP - (g / 4) * (maxP - minP);
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(W - 74, py); ctx.stroke();
    ctx.fillStyle = '#94a3b8'; ctx.font = '10.5px monospace';
    ctx.fillText(price.toFixed(1), W - 70, py + 4);
  }

  // OR15 Corridor
  const yOrH = yOf(orHigh), yOrL = yOf(orLow);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.06)';
  ctx.fillRect(0, yOrH, W - 74, yOrL - yOrH);
  ctx.strokeStyle = '#22c55e'; ctx.setLineDash([5, 4]); ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(0, yOrH); ctx.lineTo(W - 74, yOrH); ctx.stroke();
  ctx.fillStyle = '#4ade80'; ctx.font = 'bold 10.5px sans-serif';
  ctx.fillText(`Đỉnh mở cửa OR15 (${orHigh})`, 8, yOrH - 5);

  ctx.strokeStyle = '#ef4444';
  ctx.beginPath(); ctx.moveTo(0, yOrL); ctx.lineTo(W - 74, yOrL); ctx.stroke();
  ctx.fillStyle = '#f87171';
  ctx.fillText(`Đáy mở cửa OR15 (${orLow})`, 8, yOrL + 13);
  ctx.setLineDash([]);

  // Active Order Box
  const lastB = visibleBars[visibleBars.length - 1];
  if (lastB.order) {
    const ord = lastB.order;
    const xStart = Math.max(0, (ord.signal_idx - 2)) * stepX + 14;
    const xEnd = visibleBars.length * stepX + 20;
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

    ctx.font = 'bold 11px sans-serif';
    ctx.fillStyle = '#facc15'; ctx.fillText(`🎯 Điểm vào Limit: ${ord.entry} (${ord.micros} Micro)`, xStart + 5, yEnt - 4);
    ctx.fillStyle = '#fde047'; ctx.fillText(`🛡️ Mốc kéo Hòa Vốn (+1.3R): ${ord.be_trig}`, xStart + 5, yBe - 4);
    ctx.fillStyle = '#4ade80'; ctx.fillText(`💰 Chốt Lời (+2R): ${ord.tp}`, xStart + 5, yTp - 4);
    ctx.fillStyle = '#f87171'; ctx.fillText(`🛑 Cắt Lỗ: ${ord.sl}`, xStart + 5, ySl + 12);
  }

  // Session VWAP Line
  ctx.strokeStyle = '#a855f7'; ctx.lineWidth = 2; ctx.beginPath();
  let startedVwap = false;
  visibleBars.forEach((b, i) => {
    if (b.vwap === null || b.vwap < minP || b.vwap > maxP) return;
    const cx = i * stepX + 18, cy = yOf(b.vwap);
    if (!startedVwap) { ctx.moveTo(cx, cy); startedVwap = true; } else { ctx.lineTo(cx, cy); }
  });
  ctx.stroke();

  // Candlesticks
  visibleBars.forEach((b, i) => {
    const cx = i * stepX + 18;
    const isBull = b.close >= b.open;
    ctx.strokeStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.fillStyle = isBull ? '#22c55e' : '#ef4444';
    ctx.lineWidth = 1.3;
    ctx.beginPath(); ctx.moveTo(cx, yOf(b.high)); ctx.lineTo(cx, yOf(b.low)); ctx.stroke();
    const yTop = yOf(Math.max(b.open, b.close));
    const yBot = yOf(Math.min(b.open, b.close));
    const bw = Math.max(4, stepX * 0.62);
    ctx.fillRect(cx - bw / 2, yTop, bw, Math.max(2, yBot - yTop));
    if (i % 5 === 0) {
      ctx.fillStyle = '#64748b'; ctx.font = '10px sans-serif';
      ctx.fillText(b.time_vn, cx - 12, H - 7);
    }
  });
}

async function refreshAll() {
  try {
    const res = await fetch('/api/dual_live');
    const data = await res.json();
    renderSymbolPanel('mnq', data.mnq);
    renderSymbolPanel('mes', data.mes);

    JOURNAL_DATA = data.journal || [];
    document.getElementById('journalCountBadge').textContent = `${JOURNAL_DATA.length} lệnh`;

    let netSum = 0, w = 0, be = 0, l = 0;
    JOURNAL_DATA.forEach(item => {
      const o = item.order;
      if (o.state === 'CLOSED_TP') { w++; netSum += (o.realized_usd || 0); }
      else if (o.state === 'BREAKEVEN') { be++; netSum += (o.realized_usd || 0); }
      else if (o.state === 'CLOSED_SL') { l++; netSum += (o.realized_usd || 0); }
      else if (o.state === 'OPEN') { netSum += (o.floating_usd || 0); }
    });

    const curBal = 50000 + netSum;
    const ddRem = Math.max(0, 2000 + Math.min(0, netSum));
    document.getElementById('stBal').textContent = `$${curBal.toLocaleString('en-US', {maximumFractionDigits:0})}`;
    document.getElementById('stBal').style.color = netSum >= 0 ? '#4ade80' : '#f87171';
    document.getElementById('stProg').textContent = `${netSum>=0?'+':''}$${netSum.toFixed(0)} / $3,000`;
    document.getElementById('stDd').textContent = `$${ddRem.toFixed(0)} an toàn`;
    document.getElementById('stWL').textContent = `${w} Thắng - ${be} Hòa - ${l} Thua`;

    renderJournalList();
    if (document.getElementById('journalTabView').style.display === 'grid' && JOURNAL_DATA.length) {
      selectJournalTrade(selectedJournalIdx);
    }
  } catch (e) {}
}

startWallClockTicker();
refreshAll();
setInterval(refreshAll, 15000);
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
        elif parsed.path in ("/api/dual_live", "/api/live"):
            if "DUAL" in LIVE_CACHE and (time.time() - LIVE_CACHE_TS.get("DUAL", 0)) < 12.0:
                snap = LIVE_CACHE["DUAL"]
            else:
                snap = fetch_dual_live_and_journal()
                LIVE_CACHE["DUAL"] = snap
                LIVE_CACHE_TS["DUAL"] = time.time()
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
            snap = fetch_dual_live_and_journal()
            LIVE_CACHE["DUAL"] = snap
            LIVE_CACHE_TS["DUAL"] = time.time()
            urllib.request.urlopen(f"{ext_url}/api/ledger", timeout=10).read()
        except Exception:
            pass


if __name__ == "__main__":
    threading.Thread(target=_precision_clock_worker, daemon=True).start()
    server = HTTPServer(("0.0.0.0", PORT), MentorRequestHandler)
    print(f"🚀 Topstep 50K Dual-Chart Live Bot v3.4 running 24/7 at http://localhost:{PORT}")
    server.serve_forever()
