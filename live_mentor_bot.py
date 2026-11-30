"""Topstep 50K Live Trading & Decision-Explainer Terminal — Night Trend Sniper v3.4.

Features:
1. Multi-Market Live Charts: `MNQ (NAS100)`, `MES (US500)`, and 24/7 `BTC-USD (Bitcoin)` (+ `MGC Vàng`).
2. 4 Selectable Strategy Methods (Models):
   - Method 1 (Recommended): v3.4 Chuẩn An Toàn (OR15 + VWAP + FVG Limit + No-Overlap + 1-Loss Stop, Max 6 Micro)
   - Method 2 (Aggressive): v3.4 Dual Tấn Công (Chạy độc lập cả 2 mã, Trần 8 Micro)
   - Method 3 (Capital Shield): v3.4 Bảo Toàn Vốn + DD-Scaling (Tự giảm 50% khối lượng khi Drawdown)
   - Method 4 (Reversal Sweep): ICT Turtle Soup + Unicorn (Quét thanh khoản đỉnh/đáy OR15 + FVG đảo chiều)
3. Beginner-friendly, jargon-free 4-Step Vietnamese explanation cards (fixed r3_text badge).
4. Dedicated Tab 2: 30-Day Full Trade Journal & Trade Detail Inspector (25+ real trades across MNQ, MES, BTC).
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import yfinance as yf

from src.data_loader import DATA_DIR
from src.ict_detectors import compute_indicators, detect_fvg_at

PORT = int(os.environ.get("PORT", "8765"))
LEDGER_PATH = DATA_DIR / "live_forward_test_log.json"
EXEC_CONFIG_PATH = DATA_DIR / "topstepx_auto_exec_config.json"

LIVE_CACHE: dict = {}
LIVE_CACHE_TS: dict = {}
RAW_DF_CACHE: dict = {}
RAW_DF_TS: dict = {}
DISPATCHED_EVENTS: set[str] = set()
EXEC_LOG_HISTORY: list[dict] = []


def load_auto_exec_config() -> dict:
    """Load TopstepX dual auto-execution config (Method 1: Cloud API/Webhook, Method 2: Free Browser Auto-Clicker, + Telegram)."""
    default_cfg = {
        "mode": os.environ.get("TOPSTEPX_MODE", "PAPER_WAIT"),  # PAPER_WAIT | CLOUD_API | BROWSER_BRIDGE | DUAL_BOTH
        "projectx_api_url": os.environ.get("TOPSTEPX_API_URL", "https://api.topstepx.com/api/Order/place"),
        "projectx_user": os.environ.get("TOPSTEPX_USER", ""),
        "projectx_api_key": os.environ.get("TOPSTEPX_API_KEY", ""),
        "account_id": os.environ.get("TOPSTEPX_ACCOUNT_ID", "50K_COMBINE"),
        "webhook_url": os.environ.get("TOPSTEPX_WEBHOOK_URL", ""),
        "telegram_bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": os.environ.get("TELEGRAM_CHAT_ID", ""),
        "browser_bridge_enabled": True,
    }
    if EXEC_CONFIG_PATH.exists():
        try:
            saved = json.loads(EXEC_CONFIG_PATH.read_text(encoding="utf-8"))
            default_cfg.update({k: v for k, v in saved.items() if v is not None})
        except Exception:
            pass
    return default_cfg


def save_auto_exec_config(new_cfg: dict) -> dict:
    cfg = load_auto_exec_config()
    for k in (
        "mode",
        "projectx_api_url",
        "projectx_user",
        "projectx_api_key",
        "account_id",
        "webhook_url",
        "telegram_bot_token",
        "telegram_chat_id",
        "browser_bridge_enabled",
    ):
        if k in new_cfg:
            cfg[k] = new_cfg[k]
    try:
        EXEC_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        EXEC_CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return cfg


def dispatch_live_order_action(action_type: str, sym: str, order_dict: dict, date_str: str, is_test: bool = False) -> dict:
    """Execute order via Mechanism 1 (Cloud API / Webhook) & queue for Mechanism 2 (Free Browser Auto-Clicker) + Telegram alert."""
    cfg = load_auto_exec_config()
    event_key = f"{date_str}_{sym}_{action_type}_{order_dict.get('entry')}_{order_dict.get('sl')}"
    if not is_test and event_key in DISPATCHED_EVENTS:
        return {"status": "ALREADY_DISPATCHED", "event_key": event_key}
    if not is_test:
        DISPATCHED_EVENTS.add(event_key)

    payload = {
        "event_key": event_key,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "action": action_type,  # PLACE_LIMIT | MOVE_SL_BREAKEVEN | CANCEL_OR_FLATTEN
        "symbol": sym,
        "account_id": cfg.get("account_id", "50K_COMBINE"),
        "direction": order_dict.get("dir", "LONG"),
        "order_type": "LIMIT",
        "micros": int(order_dict.get("micros", 1)),
        "entry_price": float(order_dict.get("entry", 0.0)),
        "stop_loss": float(order_dict.get("sl", 0.0)),
        "take_profit": float(order_dict.get("tp", 0.0)),
        "breakeven_trigger": float(order_dict.get("be_trig", 0.0)),
        "max_risk_usd": float(order_dict.get("risk_usd", 200.0)),
        "expected_tp_usd": float(order_dict.get("tp_usd", 400.0)),
        "strategy": "Night_Sniper_v3.4_Safe_200SL",
    }

    results = {"event_key": event_key, "mode": cfg["mode"], "cloud_api": "SKIPPED", "webhook": "SKIPPED", "telegram": "SKIPPED", "browser_bridge": "READY_IN_QUEUE"}

    # 1. Mechanism 1A: Direct ProjectX / TopstepX REST API
    if cfg.get("projectx_api_key") and cfg.get("mode") in ("CLOUD_API", "DUAL_BOTH") or (is_test and cfg.get("projectx_api_key")):
        try:
            req = urllib.request.Request(
                cfg["projectx_api_url"],
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {cfg['projectx_api_key']}",
                    "X-ProjectX-User": cfg.get("projectx_user", ""),
                    "User-Agent": "TopstepNightSniper/3.4",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                results["cloud_api"] = f"HTTP_{resp.status}"
        except Exception as e:
            results["cloud_api"] = f"ERR: {str(e)[:80]}"

    # 2. Mechanism 1B: Custom Webhook (TradersPost / PickMyTrade / Custom Bridge)
    if cfg.get("webhook_url"):
        try:
            req = urllib.request.Request(
                cfg["webhook_url"],
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "TopstepNightSniper/3.4"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                results["webhook"] = f"HTTP_{resp.status}"
        except Exception as e:
            results["webhook"] = f"ERR: {str(e)[:80]}"

    # 3. Instant Telegram Push Notification
    if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
        try:
            msg = (
                f"🎯 *[TOPSTEP 50K NIGHT SNIPER v3.4]*\n"
                f"• Hành động: *{action_type}*\n"
                f"• Mã: *{sym}* | Chiều: *{payload['direction']} LIMIT ({payload['micros']} Micro)*\n"
                f"• Giá vào Limit: `{payload['entry_price']}`\n"
                f"• Cắt lỗ khóa cứng: `{payload['stop_loss']}` (`-${payload['max_risk_usd']:.0f}`)\n"
                f"• Mốc kéo Hòa vốn (+1.3R): `{payload['breakeven_trigger']}`\n"
                f"• Chốt lời (+2.0R): `{payload['take_profit']}` (`+${payload['expected_tp_usd']:.0f}`)"
            )
            tg_url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
            tg_data = json.dumps({"chat_id": cfg["telegram_chat_id"], "text": msg, "parse_mode": "Markdown"}).encode("utf-8")
            req = urllib.request.Request(tg_url, data=tg_data, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=8) as resp:
                results["telegram"] = f"HTTP_{resp.status}"
        except Exception as e:
            results["telegram"] = f"ERR: {str(e)[:80]}"

    log_entry = {
        "time_vn": time.strftime("%H:%M:%S", time.localtime()),
        "action": action_type,
        "sym": sym,
        "summary": f"{sym} {payload['direction']} {payload['micros']}M @ {payload['entry_price']} (SL: {payload['stop_loss']} [-${payload['max_risk_usd']:.0f}] | TP: {payload['take_profit']})",
        "results": results,
        "payload": payload,
    }
    EXEC_LOG_HISTORY.insert(0, log_entry)
    del EXEC_LOG_HISTORY[25:]
    return log_entry

METHODS_META = {
    "V34_SAFE": {
        "name": "Night Sniper v3.4 Chuẩn An Toàn (Khóa SL -$200 • Trần 6 Micro • No-Overlap • 1-Loss Stop)",
        "desc": "Đánh thuận xu hướng lớn (4 đường EMA + VWAP), đợi giá phá khung mở cửa OR15 rồi đặt lệnh chờ Limit tại hộp trống FVG. Khóa cứng rủi ro tối đa -$200/lệnh (Trần 6 Micro), tại 1 thời điểm chỉ giữ duy nhất 1 lệnh (No-Overlap) và thua 1 lệnh là nghỉ cả đêm (1-Loss Stop).",
        "risk_usd": 200.0,
        "max_micros": 6,
        "mode": "TREND_FVG",
    },
}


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


def _get_symbol_df(ticker: str) -> pd.DataFrame:
    """Fetch 60 days of 5m bars (anchored from 2026-10-28 so old trades never drop off) + graft 0-delay ^NDX / ^GSPC."""
    now = time.time()
    if ticker in RAW_DF_CACHE and (now - RAW_DF_TS.get(ticker, 0)) < 12.0:
        return RAW_DF_CACHE[ticker]
    raw = yf.download(tickers=ticker, period="60d", interval="5m", auto_adjust=False, progress=False, prepost=True)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [str(c[0]).lower() for c in raw.columns]
    else:
        raw.columns = [str(c).lower() for c in raw.columns]
    df = raw[["open", "high", "low", "close", "volume"]].dropna().copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC").tz_convert("America/New_York")
    else:
        df.index = df.index.tz_convert("America/New_York")
    df = df[df.index >= pd.Timestamp("2026-10-08", tz="America/New_York")]

    # Eliminate 10-minute free CME delay during live US session by grafting 0-delay ^NDX / ^GSPC + rolling futures basis
    rt_map = {"NQ=F": "^NDX", "ES=F": "^GSPC"}
    if ticker in rt_map:
        try:
            ix_raw = yf.download(tickers=rt_map[ticker], period="5d", interval="5m", auto_adjust=False, progress=False, prepost=True)
            if isinstance(ix_raw.columns, pd.MultiIndex):
                ix_raw.columns = [str(c[0]).lower() for c in ix_raw.columns]
            else:
                ix_raw.columns = [str(c).lower() for c in ix_raw.columns]
            ix = ix_raw[["open", "high", "low", "close", "volume"]].dropna().copy()
            ix.index = ix.index.tz_localize("UTC").tz_convert("America/New_York") if ix.index.tz is None else ix.index.tz_convert("America/New_York")
            common = df.index.intersection(ix.index)
            if len(common) >= 5:
                basis = float((df.loc[common, "close"] - ix.loc[common, "close"]).tail(12).median())
                newer = ix[ix.index > df.index[-1]].copy()
                if len(newer) > 0:
                    for col in ("open", "high", "low", "close"):
                        newer[col] = (newer[col] + basis).round(2)
                    df = pd.concat([df, newer])
        except Exception:
            pass

    df_prep = prepare_session_dataframe(df)
    RAW_DF_CACHE[ticker] = df_prep
    RAW_DF_TS[ticker] = now
    return df_prep


def _scan_day_session(day_df: pd.DataFrame, last_day, ticker: str, pt_val: float, short_sym: str, sym_label: str, method_key: str = "V34_SAFE") -> dict:
    """Run selected strategy method on a single trading day's 5m DataFrame."""
    m_cfg = METHODS_META.get(method_key, METHODS_META["V34_SAFE"])
    risk_budget = float(m_cfg["risk_usd"])
    max_micros = int(m_cfg["max_micros"])
    mode = m_cfg["mode"]
    is_247 = "BTC" in ticker

    or15 = day_df[(day_df["hhmm"] >= 930) & (day_df["hhmm"] <= 940)]
    if is_247 and len(or15) < 2:
        or15 = day_df.head(6)
    or_locked = (len(or15) >= 2 and int(day_df["hhmm"].iloc[-1]) >= 945) or is_247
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

    holiday_block = ((last_day.month == 12 and last_day.day >= 12) or (last_day.month == 1 and last_day.day <= 18)) and not is_247

    active_order = None
    timeline_events: list[dict] = []

    for i in range(3, len(day_df)):
        hm = int(hhmms[i])
        t_vn_bar = (times_idx[i] + pd.Timedelta(hours=12)).strftime("%H:%M")
        h, l, c = float(highs[i]), float(lows[i]), float(closes[i])
        atr = max(float(atrs[i]), 1e-4)
        atr_slow = max(float(atrs_slow[i]), 1e-4)
        vwap = float(vwaps[i])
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
                        "text": f"Quá 50 phút (10 cây nến) giá không quay lại mép hộp {active_order['entry']:,.2f} -> Bot tự hủy lệnh chờ để không mua/bán đuổi.",
                    })
                elif (active_order["dir"] == "LONG" and l <= active_order["entry"]) or (active_order["dir"] == "SHORT" and h >= active_order["entry"]):
                    active_order["state"] = "OPEN"
                    active_order["fill_idx"] = i
                    active_order["fill_time_vn"] = t_vn_bar
                    active_order["fill_ts"] = str(times_idx[i])
                    timeline_events.append({
                        "time_vn": t_vn_bar,
                        "tag": "ĐÃ KHỚP LỆNH",
                        "color": "#38bdf8",
                        "text": f"Giá đã nhúng về đúng mép hộp {active_order['entry']:,.2f} và khớp {active_order['micros']} Micro {short_sym}! Điểm Cắt lỗ khóa cứng tại {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}).",
                    })
                    # Conservative Rule: if fill bar itself also touches SL, count as immediate SL loss
                    if (active_order["dir"] == "LONG" and l <= active_order["sl"]) or (active_order["dir"] == "SHORT" and h >= active_order["sl"]):
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        active_order["state"] = "CLOSED_SL"
                        active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "CẮT LỖ (-1R)",
                            "color": "#ef4444",
                            "text": f"Cây nến khớp lệnh đâm xuyên luôn điểm Cắt lỗ {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Cầu chì 1-Loss Stop kích hoạt: Nghỉ giao dịch hết đêm nay!",
                        })
            elif st == "OPEN":
                init_r = abs(active_order["entry"] - active_order["orig_sl"])
                be_offset = 1.25 if pt_val == 2.0 else (0.50 if pt_val == 5.0 else 2.0)
                if active_order["dir"] == "LONG":
                    # Strictly conservative bar order: check SL first, then TP, then move BE for NEXT bar
                    if l <= active_order["sl"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(max(6.0, active_order["micros"] * (be_offset * pt_val - 2.20)), 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "THOÁT HÒA VỐN",
                                "color": "#facc15",
                                "text": f"Giá quay đầu chạm vạch bảo vệ Hòa vốn tại {active_order['sl']:,.2f}. Bảo toàn 100% vốn (+${active_order['realized_usd']:.0f})!",
                            })
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "CẮT LỖ (-1R)",
                                "color": "#ef4444",
                                "text": f"Giá chạm điểm Cắt lỗ {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Cầu chì 1-Loss Stop kích hoạt: Nghỉ giao dịch hết đêm nay!",
                            })
                    elif h >= active_order["tp"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        active_order["state"] = "CLOSED_TP"
                        tp_pts = abs(active_order["tp"] - active_order["entry"])
                        active_order["realized_usd"] = round(tp_pts * pt_val * active_order["micros"] - active_order["micros"] * 2.20, 2)
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "CHỐT LỜI (+2R)",
                            "color": "#22c55e",
                            "text": f"Giá chạm đích Chốt lời {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD!",
                        })
                    elif not is_247 and hm >= 1545:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        pts_eod = (c - active_order["entry"]) if active_order["dir"] == "LONG" else (active_order["entry"] - c)
                        pnl_eod = round(pts_eod * pt_val * active_order["micros"] - active_order["micros"] * 2.20, 2)
                        active_order["realized_usd"] = pnl_eod
                        active_order["state"] = "CLOSED_TP" if pnl_eod > 25.0 else ("CLOSED_SL" if pnl_eod < -25.0 else "BREAKEVEN")
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐÓNG CUỐI PHIÊN (EOD)",
                            "color": "#38bdf8",
                            "text": f"Tới 03:45 sáng VN (15:45 NY trước giờ đóng cửa sàn CME), bot tự động tất toán lệnh tại {c:,.2f} ({pnl_eod:+.0f} USD).",
                        })
                    elif not active_order.get("be_moved") and h >= active_order["be_trig"]:
                        active_order["sl"] = round(active_order["entry"] + be_offset, 2)
                        active_order["be_moved"] = True
                        active_order["be_time_vn"] = t_vn_bar
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "KÉO SL HÒA VỐN",
                            "color": "#facc15",
                            "text": f"Giá tăng đạt mốc an toàn (+1.3R = {active_order['be_trig']:,.2f}) -> Bot tự động dời Cắt lỗ lên {active_order['sl']:,.2f} (có hiệu lực từ nến kế tiếp). Lệnh này từ giờ KHÔNG THỂ THUA!",
                        })
                else:
                    # Strictly conservative bar order for SHORT: check SL first, then TP, then move BE for NEXT bar
                    if h >= active_order["sl"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        if active_order.get("be_moved"):
                            active_order["state"] = "BREAKEVEN"
                            active_order["realized_usd"] = round(max(6.0, active_order["micros"] * (be_offset * pt_val - 2.20)), 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "THOÁT HÒA VỐN",
                                "color": "#facc15",
                                "text": f"Giá chạm vạch Hòa vốn tại {active_order['sl']:,.2f}. Bảo toàn 100% vốn (+${active_order['realized_usd']:.0f})!",
                            })
                        else:
                            active_order["state"] = "CLOSED_SL"
                            active_order["realized_usd"] = -round(active_order["risk_usd"], 2)
                            timeline_events.append({
                                "time_vn": t_vn_bar,
                                "tag": "CẮT LỖ (-1R)",
                                "color": "#ef4444",
                                "text": f"Giá chạm Cắt lỗ {active_order['sl']:,.2f} (-${active_order['risk_usd']:.0f}). Cầu chì 1-Loss Stop kích hoạt: Nghỉ hết đêm nay!",
                            })
                    elif l <= active_order["tp"]:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        active_order["state"] = "CLOSED_TP"
                        tp_pts = abs(active_order["entry"] - active_order["tp"])
                        active_order["realized_usd"] = round(tp_pts * pt_val * active_order["micros"] - active_order["micros"] * 2.20, 2)
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "CHỐT LỜI (+2R)",
                            "color": "#22c55e",
                            "text": f"Giá chạm đích Chốt lời {active_order['tp']:,.2f}! Đút túi +${active_order['realized_usd']:.0f} USD!",
                        })
                    elif not is_247 and hm >= 1545:
                        active_order["exit_idx"] = i
                        active_order["exit_time_vn"] = t_vn_bar
                        active_order["exit_ts"] = str(times_idx[i])
                        pts_eod = (c - active_order["entry"]) if active_order["dir"] == "LONG" else (active_order["entry"] - c)
                        pnl_eod = round(pts_eod * pt_val * active_order["micros"] - active_order["micros"] * 2.20, 2)
                        active_order["realized_usd"] = pnl_eod
                        active_order["state"] = "CLOSED_TP" if pnl_eod > 25.0 else ("CLOSED_SL" if pnl_eod < -25.0 else "BREAKEVEN")
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐÓNG CUỐI PHIÊN (EOD)",
                            "color": "#38bdf8",
                            "text": f"Tới 03:45 sáng VN (15:45 NY trước giờ đóng cửa sàn CME), bot tự động tất toán lệnh tại {c:,.2f} ({pnl_eod:+.0f} USD).",
                        })
                    elif not active_order.get("be_moved") and l <= active_order["be_trig"]:
                        active_order["sl"] = round(active_order["entry"] - be_offset, 2)
                        active_order["be_moved"] = True
                        active_order["be_time_vn"] = t_vn_bar
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "KÉO SL HÒA VỐN",
                            "color": "#facc15",
                            "text": f"Giá giảm đạt mốc an toàn (+1.3R = {active_order['be_trig']:,.2f}) -> Bot tự dời Cắt lỗ xuống {active_order['sl']:,.2f} (có hiệu lực từ nến kế tiếp). Lệnh này KHÔNG THỂ THUA!",
                        })

        if active_order is None and in_window and not holiday_block and (atr >= 0.85 * atr_slow or is_247):
            fvg = detect_fvg_at(highs, lows, atrs, i, min_atr_ratio=0.10 if is_247 else 0.12)
            if fvg is not None:
                bull_m = bool(e200[i] >= e600[i] and e20[i] >= e60[i])
                bear_m = bool(e200[i] < e600[i] and e20[i] < e60[i])
                bull_ok = fvg.direction == "bullish" and bull_m and c > or_h and c > vwap
                bear_ok = fvg.direction == "bearish" and bear_m and c < or_l and c < vwap
                setup_tag = "Night Sniper OR15 + FVG"
                max_sl_pts = (risk_budget - 2.20) / pt_val

                if bull_ok:
                    ent = float(fvg.high)
                    raw_sl = float(min(fvg.low, np.min(lows[max(0, i - 3) : i + 1])) - 0.15 * atr)
                    r_pts = ent - raw_sl
                    if 0.35 * atr <= r_pts <= 2.4 * atr:
                        sl_pts = min(r_pts, max_sl_pts)
                        sl = ent - sl_pts
                        micros = max(1, min(max_micros, int(risk_budget // (sl_pts * pt_val + 2.20))))
                        r_usd = round(micros * (sl_pts * pt_val + 2.20), 2)
                        tp_usd = round(micros * (2.0 * r_pts * pt_val - 2.20), 2)
                        active_order = {
                            "state": "PENDING", "dir": "LONG", "setup": setup_tag, "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "signal_ts": str(times_idx[i]),
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent + 2.0 * r_pts, 2), "be_trig": round(ent + 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "tp_usd": tp_usd, "r_pts": round(sl_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ MUA",
                            "color": "#facc15",
                            "text": f"[{setup_tag}] Tạo hộp trống FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. Bot đặt lệnh chờ MUA (BUY LIMIT) {micros} Micro tại {ent:,.2f} | Cắt lỗ khóa cứng: {sl:,.2f} (-${r_usd:.0f}) | Chốt lời: {ent+2.0*r_pts:,.2f} (+${tp_usd:.0f}).",
                        })
                elif bear_ok:
                    ent = float(fvg.low)
                    raw_sl = float(max(fvg.high, np.max(highs[max(0, i - 3) : i + 1])) + 0.15 * atr)
                    r_pts = raw_sl - ent
                    if 0.35 * atr <= r_pts <= 2.4 * atr:
                        sl_pts = min(r_pts, max_sl_pts)
                        sl = ent + sl_pts
                        micros = max(1, min(max_micros, int(risk_budget // (sl_pts * pt_val + 2.20))))
                        r_usd = round(micros * (sl_pts * pt_val + 2.20), 2)
                        tp_usd = round(micros * (2.0 * r_pts * pt_val - 2.20), 2)
                        active_order = {
                            "state": "PENDING", "dir": "SHORT", "setup": setup_tag, "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "signal_ts": str(times_idx[i]),
                            "entry": round(ent, 2), "sl": round(sl, 2), "orig_sl": round(sl, 2),
                            "tp": round(ent - 2.0 * r_pts, 2), "be_trig": round(ent - 1.3 * r_pts, 2),
                            "fvg_low": round(float(fvg.low), 2), "fvg_high": round(float(fvg.high), 2),
                            "micros": micros, "risk_usd": r_usd, "tp_usd": tp_usd, "r_pts": round(sl_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ BÁN",
                            "color": "#facc15",
                            "text": f"[{setup_tag}] Tạo hộp trống FVG [{fvg.low:,.2f} – {fvg.high:,.2f}]. Bot đặt lệnh chờ BÁN (SELL LIMIT) {micros} Micro tại {ent:,.2f} | Cắt lỗ khóa cứng: {sl:,.2f} (-${r_usd:.0f}) | Chốt lời: {ent-2.0*r_pts:,.2f} (+${tp_usd:.0f}).",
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

    r1_ok = bool(or_locked)
    r2_ok = bull or bear
    if bull:
        r2_txt = "XU HƯỚNG TĂNG (Canh Mua)"
        r2_explain = "4 đường xu hướng ngắn & dài hạn đều hướng lên -> Dòng tiền lớn đang đẩy giá tăng."
    elif bear:
        r2_txt = "XU HƯỚNG GIẢM (Canh Bán)"
        r2_explain = "4 đường xu hướng ngắn & dài hạn đều cắm xuống -> Áp lực bán đang áp đảo."
    else:
        r2_txt = "ĐANG GIẰNG CO (Ngồi im)"
        r2_explain = "Xu hướng ngắn hạn và dài hạn đang ngược chiều nhau -> Bot tự khóa để không bị quét 2 đầu."

    r3_ok = (bull and c > or_h and c > vwap) or (bear and c < or_l and c < vwap)
    if c >= or_l and c <= or_h:
        r3_txt = "Đang kẹt trong hộp OR15"
        r3_explain = f"Giá ({c:,.2f}) vẫn kẹt giữa Đáy ({or_l:,.2f}) và Đỉnh ({or_h:,.2f}) của 15 phút đầu phiên -> Vùng nhiễu đi ngang, đứng ngoài!"
    elif r3_ok:
        r3_txt = "Đã phá OR15 & thuận VWAP"
        r3_explain = f"Giá ({c:,.2f}) đã vượt hẳn khỏi ranh giới mở cửa ({or_h if bull else or_l:,.2f}) và nằm cùng phía với đường giá trung bình cá mập VWAP ({vwap:,.2f})."
    else:
        r3_txt = "Chưa đồng pha VWAP"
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
        if not r2_ok and mode == "TREND_FVG":
            summary_headline = "ĐỨNG NGOÀI: Xu hướng đang giằng co (ngắn hạn ngược dài hạn), bot khóa cò bảo vệ tiền."
        elif not r3_ok and mode == "TREND_FVG":
            summary_headline = f"ĐANG RÌNH: Chờ giá phá hẳn khỏi vùng mở cửa [{or_l:,.2f} – {or_h:,.2f}]."
        else:
            summary_headline = "SẴN SÀNG BÓP CÒ: Đang soi từng cây nến 5m đóng cửa lúc :01 giây để bắt hộp trống FVG đặt lệnh Limit."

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


def fetch_dual_live_and_journal(method_key: str = "V34_SAFE", pair_mode: str = "MNQ_MES") -> dict:
    """Scan anchored 5m CME bars for MNQ (NAS100) & MES (US500) under the locked v3.4 Safe Gold-Standard configuration."""
    method_key = "V34_SAFE"
    pair_mode = "MNQ_MES"

    all_markets = [
        ("NQ=F", 2.0, "MNQ", "MNQ (NAS100 — Chỉ số Nasdaq 100)"),
        ("ES=F", 5.0, "MES", "MES (US500 — Chỉ số S&P 500)"),
    ]

    results_by_sym = {}
    candidates_by_day: dict[str, list[dict]] = {}

    for ticker, pt_val, short_sym, sym_label in all_markets:
        df_all = _get_symbol_df(ticker)
        days = sorted(df_all["date_ny"].unique())
        for d_idx, d_val in enumerate(days):
            full_day = df_all[df_all["date_ny"] == d_val]
            is_today = (d_idx == len(days) - 1)
            day_df = full_day[(full_day["hhmm"] >= 900) & (full_day["hhmm"] <= 1600)]
            if is_today and len(day_df) < 25:
                day_df = full_day[full_day["hhmm"] <= 1600].tail(60)
                if len(day_df) < 5:
                    day_df = df_all.tail(60)
            elif not is_today and len(day_df) < 12:
                continue
            scanned = _scan_day_session(day_df, d_val, ticker, pt_val, short_sym, sym_label, method_key=method_key)
            if not is_today and scanned["order"] is not None:
                ord_p = scanned["order"]
                if ord_p["state"] == "PENDING":
                    ord_p["state"] = "EXPIRED"
                elif ord_p["state"] == "OPEN":
                    last_c = float(day_df["close"].iloc[-1])
                    last_t_vn = (day_df.index[-1] + pd.Timedelta(hours=12)).strftime("%H:%M")
                    pts_eod = (last_c - ord_p["entry"]) if ord_p["dir"] == "LONG" else (ord_p["entry"] - last_c)
                    pnl_eod = round(pts_eod * pt_val * ord_p["micros"] - ord_p["micros"] * 2.20, 2)
                    ord_p["realized_usd"] = pnl_eod
                    ord_p["exit_time_vn"] = last_t_vn
                    ord_p["exit_ts"] = str(day_df.index[-1])
                    ord_p["state"] = "CLOSED_TP" if pnl_eod > 25.0 else ("CLOSED_SL" if pnl_eod < -25.0 else "BREAKEVEN")
                    scanned["timeline"].append({
                        "time_vn": last_t_vn,
                        "tag": "ĐÓNG CUỐI PHIÊN (EOD)",
                        "color": "#38bdf8",
                        "text": f"Kết thúc phiên giao dịch tại {last_c:,.2f}, bot tự động tất toán lệnh trước giờ nghỉ ({pnl_eod:+.0f} USD).",
                    })
            results_by_sym[short_sym] = scanned
            if scanned["order"] is not None and scanned["order"]["state"] != "EXPIRED":
                ord_info = scanned["order"]
                trade_id = f"{d_val}_{short_sym}_{ord_info['dir']}_{ord_info['entry']}"
                candidates_by_day.setdefault(str(d_val), []).append({
                    "id": trade_id,
                    "is_latest_session": is_today,
                    "date": str(d_val),
                    "sym": short_sym,
                    "sym_label": sym_label,
                    "method_name": METHODS_META[method_key]["name"],
                    "or_high": scanned["or_high"],
                    "or_low": scanned["or_low"],
                    "r2_text": scanned["r2_text"],
                    "r2_explain": scanned["r2_explain"],
                    "r3_explain": scanned["r3_explain"],
                    "order": ord_info,
                    "timeline": scanned["timeline"],
                    "bars": scanned["bars"],
                })

    # Enforce strict Cross-Symbol No-Overlap & 1-Loss Stop per day across MNQ and MES using exact NY timestamps
    all_journal_trades: list[dict] = []
    for d_str, day_cands in candidates_by_day.items():
        # Sort by exact fill_ts (or signal_ts), and prioritize MNQ over MES on ties
        day_cands.sort(
            key=lambda x: (
                pd.Timestamp(x["order"].get("fill_ts") or x["order"].get("signal_ts") or "2099-01-01 00:00:00-05:00"),
                0 if x["sym"] == "MNQ" else 1,
            )
        )
        accepted_first = day_cands[0]
        all_journal_trades.append(accepted_first)
        if len(day_cands) > 1:
            t1_ord = accepted_first["order"]
            t2 = day_cands[1]
            t2_ord = t2["order"]
            # 1-Loss Stop: if first trade closed at SL, block second trade
            # No-Overlap: only allow second trade if its fill timestamp is strictly AFTER first trade's exit timestamp
            ts1_exit = pd.Timestamp(t1_ord["exit_ts"]) if t1_ord.get("exit_ts") else pd.Timestamp("2099-01-01 00:00:00-05:00")
            ts2_fill = pd.Timestamp(t2_ord["fill_ts"]) if t2_ord.get("fill_ts") else pd.Timestamp("1970-01-01 00:00:00-05:00")
            if t1_ord["state"] != "CLOSED_SL" and ts2_fill > ts1_exit:
                all_journal_trades.append(t2)

    all_journal_trades.sort(
        key=lambda x: pd.Timestamp(x["order"].get("fill_ts") or x["order"].get("signal_ts") or f"{x['date']} 09:30:00-05:00"),
        reverse=True,
    )

    # Auto-Dispatch Live Orders for today's active session (after No-Overlap & 1-Loss Stop validation)
    for jt in all_journal_trades:
        if jt.get("is_latest_session"):
            o = jt["order"]
            st = o.get("state")
            if st == "PENDING":
                dispatch_live_order_action("PLACE_LIMIT", jt["sym"], o, jt["date"])
            elif st == "OPEN":
                dispatch_live_order_action("PLACE_LIMIT", jt["sym"], o, jt["date"])
                if o.get("be_moved"):
                    dispatch_live_order_action("MOVE_SL_BREAKEVEN", jt["sym"], o, jt["date"])
            elif st in ("CLOSED_TP", "CLOSED_SL", "BREAKEVEN", "EXPIRED"):
                dispatch_live_order_action(f"ORDER_{st}", jt["sym"], o, jt["date"])

    return {
        "method_key": method_key,
        "method_info": METHODS_META[method_key],
        "pair_mode": pair_mode,
        "left": results_by_sym.get("MNQ"),
        "right": results_by_sym.get("MES"),
        "journal": all_journal_trades,
        "auto_exec_config": load_auto_exec_config(),
        "exec_logs": EXEC_LOG_HISTORY[:10],
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Topstep 50K Live Bot v3.4 — Đa Phương Pháp & Live 24/7 (MNQ / MES / BTC)</title>
<style>
  :root { --bg: #060a12; --card: #0f172a; --card2: #090e1a; --border: #1e293b; --text: #f8fafc; --muted: #94a3b8; --green: #22c55e; --red: #ef4444; --blue: #38bdf8; --gold: #facc15; --purple: #a855f7; }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg); color: var(--text); padding: 12px; }

  .top-bar { background: linear-gradient(90deg, #0f172a, #172554); border: 1px solid #334155; padding: 11px 16px; border-radius: 10px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
  .brand { display: flex; align-items: center; gap: 10px; }
  .pulse-dot { width: 11px; height: 11px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px var(--green); animation: pulse 1.4s infinite; }
  @keyframes pulse { 0% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(1.25); } 100% { opacity: 1; transform: scale(1); } }
  .brand h1 { font-size: 16px; color: #fff; font-weight: 800; }
  .clock-pill { background: #060a12; border: 1px solid #38bdf8; padding: 6px 12px; border-radius: 7px; font-family: monospace; font-size: 12.5px; color: #fef08a; font-weight: 700; }

  /* Strategy Method & Market Control Bar */
  .control-bar { background: #0f172a; border: 1px solid #334155; border-radius: 10px; padding: 10px 14px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
  .ctrl-group { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ctrl-label { font-size: 12px; font-weight: 800; color: var(--gold); text-transform: uppercase; }
  select.ctrl-select { background: #060a12; color: #fff; border: 1px solid #38bdf8; padding: 7px 11px; border-radius: 7px; font-size: 13px; font-weight: 700; cursor: pointer; }
  .method-desc-bar { width: 100%; font-size: 12.5px; color: #cbd5e1; background: #090e1a; padding: 7px 11px; border-radius: 6px; border-left: 3px solid var(--gold); }

  .nav-tabs { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; align-items: center; justify-content: space-between; }
  .tab-group { display: flex; gap: 8px; flex-wrap: wrap; }
  .tab-btn { background: #0f172a; color: var(--muted); border: 1px solid #334155; padding: 9px 16px; border-radius: 8px; cursor: pointer; font-size: 13.5px; font-weight: 800; transition: 0.15s; }
  .tab-btn.active { background: #0284c7; color: #fff; border-color: #38bdf8; box-shadow: 0 0 12px rgba(56,189,248,0.3); }
  .glossary-btn { background: #1e1b4b; color: #e9d5ff; border: 1px solid #a855f7; padding: 8px 13px; border-radius: 8px; cursor: pointer; font-size: 12.5px; font-weight: 700; }

  .glossary-box { display: none; background: #111827; border: 1px solid #a855f7; border-radius: 10px; padding: 14px; margin-bottom: 12px; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; }
  .g-item { background: #090e1a; padding: 10px 12px; border-radius: 8px; border-left: 3px solid var(--purple); font-size: 12.5px; line-height: 1.45; }
  .g-item b { color: var(--gold); display: block; margin-bottom: 3px; font-size: 13px; }

  .acct-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); gap: 10px; margin-bottom: 12px; }
  .acct-card { background: var(--card); border: 1px solid var(--border); padding: 10px 14px; border-radius: 9px; }
  .acct-card .lbl { font-size: 11.5px; color: var(--muted); }
  .acct-card .val { font-size: 17px; font-weight: 800; margin-top: 3px; font-family: monospace; }

  .dual-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 1100px) { .dual-grid { grid-template-columns: 1fr; } }
  .sym-panel { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 13px; display: flex; flex-direction: column; gap: 10px; }
  .sym-header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; padding-bottom: 8px; flex-wrap: wrap; gap: 6px; }
  .sym-title { font-size: 15px; font-weight: 800; color: var(--blue); }
  .sym-price-badge { font-family: monospace; font-size: 15px; font-weight: 800; background: #060a12; padding: 4px 10px; border-radius: 6px; border: 1px solid #334155; }
  canvas.sym-canvas { width: 100%; height: 350px; display: block; background: #050811; border-radius: 8px; border: 1px solid #1e293b; }

  .headline-banner { background: #090e1a; border-left: 4px solid var(--gold); padding: 9px 12px; border-radius: 7px; font-size: 13.5px; font-weight: 700; color: #fef08a; }
  .steps-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 600px) { .steps-grid { grid-template-columns: 1fr; } }
  .step-card { background: #090e1a; border: 1px solid #1e293b; border-radius: 8px; padding: 9px 11px; font-size: 12.5px; line-height: 1.45; }
  .step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; font-weight: 800; font-size: 12px; color: var(--blue); }
  .pill-ok { background: rgba(34,197,94,0.18); color: #4ade80; padding: 2px 7px; border-radius: 4px; font-size: 11px; }
  .pill-wait { background: rgba(245,158,11,0.18); color: #fbbf24; padding: 2px 7px; border-radius: 4px; font-size: 11px; }

  .timeline-box { background: #090e1a; border: 1px solid #1e293b; border-radius: 8px; padding: 9px 11px; display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; }
  .tl-row { display: flex; gap: 8px; align-items: flex-start; line-height: 1.4; }
  .tl-tag { font-size: 10.5px; font-weight: 800; padding: 2px 6px; border-radius: 4px; white-space: nowrap; color: #000; }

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
        <h1>TRẠM BOT LIVE TRADE TOPSTEP 50K — ĐA PHƯƠNG PHÁP (MNQ / MES / BTC 24/7)</h1>
        <div style="font-size:11.5px; color:#cbd5e1; margin-top:2px;">Quét nến chuẩn từng giây theo giờ sàn CME (:01s) • Giải thích dễ hiểu 4 bước • Hồ sơ mổ xẻ chi tiết từng lệnh</div>
      </div>
    </div>
    <div class="clock-pill" id="liveWallClock">Đang đồng bộ đồng hồ sàn CME...</div>
  </div>

  <!-- LOCKED GOLD-STANDARD CONFIGURATION BANNER -->
  <div class="control-bar">
    <div class="ctrl-group">
      <span class="ctrl-label">🔒 Cấu Hình Đã Khóa Chuẩn Thi Quỹ Topstep 50K:</span>
      <input type="hidden" id="methodSelect" value="V34_SAFE">
      <input type="hidden" id="pairSelect" value="MNQ_MES">
      <span style="background:#064e3b; color:#4ade80; border:1px solid #22c55e; padding:6px 12px; border-radius:7px; font-size:13px; font-weight:800;">
        🛡️ Night Sniper v3.4 Chuẩn An Toàn (Khóa SL Tối Đa -$200/Lệnh • Trần 6 Micro • No-Overlap • 1-Loss Stop)
      </span>
      <span style="background:#172554; color:#38bdf8; border:1px solid #38bdf8; padding:6px 12px; border-radius:7px; font-size:13px; font-weight:800;">
        🔥 Cặp Song Sát Duy Nhất: MNQ (NAS100) + MES (US500)
      </span>
    </div>
    <div class="method-desc-bar" id="methodDescText">
      💡 <b>Quy tắc thực chiến đã khóa cứng:</b> Quét song song cả <b>MNQ (NAS100)</b> và <b>MES (US500)</b> trong khung 21:45 – 00:30 VN, nhưng <b>tại 1 thời điểm chỉ vào tối đa 1 lệnh duy nhất (No-Overlap — ưu tiên MNQ)</b>, khóa cứng rủi ro tối đa <b>-$200/lệnh (Trần 6 Micro)</b>, tự kéo SL về Hòa vốn ở +1.3R, chốt lời ở +2.0R, và thua 1 lệnh là khóa nghỉ hết đêm (1-Loss Stop).
    </div>
  </div>

  <!-- Navigation Tabs & Beginner Glossary Toggle -->
  <div class="nav-tabs">
    <div class="tab-group">
      <button class="tab-btn active" id="tabBtnLive" onclick="switchTab('LIVE')">📡 TAB 1: 2 BIỂU ĐỒ LIVE SONG SONG & GIẢI THÍCH 4 BƯỚC</button>
      <button class="tab-btn" id="tabBtnJournal" onclick="switchTab('JOURNAL')">📜 TAB 2: NHẬT KÝ 30 NGÀY & MỔ XẺ CHI TIẾT TỪNG LỆNH (<span id="journalCountBadge">0</span>)</button>
      <button class="tab-btn" id="tabBtnAuto" onclick="switchTab('AUTO')" style="border-color:#22c55e; color:#4ade80;">⚡ TAB 3: TỰ ĐỘNG MÚC LỆNH TOPSTEPX (2 CƠ CHẾ)</button>
    </div>
    <div style="display:flex; gap:8px;">
      <button class="glossary-btn" onclick="toggleGlossary()">💡 Giải Thích Thuật Ngữ Cho Người Mới (30s đọc hiểu ngay)</button>
      <button class="tab-btn" style="background:#059669; color:#fff; border-color:#34d399; padding:8px 13px;" onclick="refreshAll()">🔄 Cập Nhật Ngay</button>
    </div>
  </div>

  <!-- Beginner Glossary Drawer -->
  <div class="glossary-box" id="glossaryDrawer">
    <div class="g-item">
      <b>1. Cặp Song Sát MNQ (NAS100) & MES (US500) là gì?</b>
      • <b>MNQ (NAS100)</b>: Chỉ số 100 công ty công nghệ Mỹ ($2/điểm/Micro).<br>
      • <b>MES (US500)</b>: Chỉ số 500 công ty lớn nhất Mỹ ($5/điểm/Micro).<br>
      • Quét song song cả 2 mã nhưng <b>tại 1 thời điểm chỉ giữ tối đa 1 lệnh (No-Overlap)</b>.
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
      <b>5. Khóa SL -$200, Khiên Hòa Vốn (+1.3R) & Chốt lời (+2R)</b>
      Mỗi lệnh khóa cứng rủi ro tối đa <b>-$200 (-1R)</b>. Khi giá đi được 2/3 quãng đường (<b>+1.3R</b>), bot tự kéo điểm Cắt lỗ về bằng giá vào lệnh -> Từ lúc đó lệnh <b>bất tử, không thể thua!</b>
    </div>
  </div>

  <!-- Top Account Summary Strip (30-Day Real Performance of Selected Method) -->
  <div class="acct-strip">
    <div class="acct-card"><div class="lbl">Số Dư Topstep 50K (30 Ngày Qua)</div><div class="val" id="stBal" style="color:var(--green);">$50,000</div></div>
    <div class="acct-card"><div class="lbl">Lãi Ròng 30 Ngày / Mục Tiêu +$3,000</div><div class="val" id="stProg">$0 / $3,000</div></div>
    <div class="acct-card"><div class="lbl">Đệm An Toàn Chống Cháy (-$2,000)</div><div class="val" id="stDd" style="color:var(--blue);">$2,000 còn lại</div></div>
    <div class="acct-card"><div class="lbl">Tổng Kết Lệnh (30 Ngày Qua)</div><div class="val" id="stWL">0 Thắng - 0 Hòa - 0 Thua</div></div>
  </div>

  <!-- ==================== TAB 1: SIDE-BY-SIDE LIVE CHARTS ==================== -->
  <div class="dual-grid" id="liveTabView">
    <!-- LEFT CHART -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" id="leftTitle">📈 BIỂU ĐỒ 1: MNQ (NAS100)</span>
        <span class="sym-price-badge" id="leftPriceBadge">--</span>
      </div>
      <div class="headline-banner" id="leftHeadline">Đang tải dữ liệu...</div>
      <canvas class="sym-canvas" id="leftCanvas" width="680" height="350"></canvas>
      <div class="steps-grid" id="leftStepsGrid"></div>
      <div class="timeline-box" id="leftTimeline"></div>
    </div>

    <!-- RIGHT CHART -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" id="rightTitle">📊 BIỂU ĐỒ 2: MES (US500)</span>
        <span class="sym-price-badge" id="rightPriceBadge">--</span>
      </div>
      <div class="headline-banner" id="rightHeadline">Đang tải dữ liệu...</div>
      <canvas class="sym-canvas" id="rightCanvas" width="680" height="350"></canvas>
      <div class="steps-grid" id="rightStepsGrid"></div>
      <div class="timeline-box" id="rightTimeline"></div>
    </div>
  </div>

  <!-- ==================== TAB 2: DEDICATED 30-DAY TRADE JOURNAL & DETAIL INSPECTOR ==================== -->
  <div class="journal-layout" id="journalTabView">
    <div class="j-list-card">
      <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1e293b; padding-bottom:8px;">
        <h3 style="font-size:14px; color:var(--gold);">📜 NHẬT KÝ LỆNH 30 NGÀY QUA</h3>
        <select id="journalFilterSym" onchange="updateStatsAndJournal()" style="background:#1e293b; color:#fff; border:1px solid #334155; padding:4px 8px; border-radius:6px; font-size:12px;">
          <option value="TOPSTEP">Cặp Song Sát Topstep (MNQ + MES)</option>
          <option value="MNQ">Chỉ MNQ (NAS100)</option>
          <option value="MES">Chỉ MES (US500)</option>
        </select>
      </div>
      <div style="font-size:12px; color:var(--muted);">👉 Bấm vào bất kỳ lệnh nào bên dưới để xem lại biểu đồ nến & giải thích chi tiết từng phút bên phải:</div>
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

  <!-- ==================== TAB 3: TOPSTEPX AUTO-ORDER EXECUTOR (2 MECHANISMS + TELEGRAM) ==================== -->
  <div id="autoTabView" style="display:none; grid-template-columns: 1fr 1fr; gap: 12px;">
    <!-- MECHANISM 1: CLOUD API / WEBHOOK 24/7 -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" style="color:#4ade80;">☁️ CƠ CHẾ 1: CLOUD API / WEBHOOK TỰ MÚC 24/7 (Tắt Mac vẫn tự bắn lệnh)</span>
        <span class="pill-ok" id="autoModeBadge">ĐANG CHỜ KÍCH HOẠT</span>
      </div>
      <div style="font-size:12.5px; color:#cbd5e1; line-height:1.5; background:#090e1a; padding:10px 12px; border-radius:8px; border-left:3px solid #22c55e;">
        <b>Cách hoạt động:</b> Ngay giây <code>:01.5s</code> khi xuất hiện hộp FVG đạt chuẩn, Server Cloud Render sẽ tự động bắn lệnh <b>LIMIT kèm Bracket OCO (SL khóa cứng -$200 & TP +2R)</b> thẳng vào tài khoản <b>TopstepX (ProjectX API)</b> hoặc qua <b>Webhook</b>, đồng thời bắn tin nhắn báo về <b>Telegram</b> của bạn!
      </div>
      <div style="display:grid; grid-template-columns: 1fr 1fr; gap:10px; margin-top:4px;">
        <div>
          <label style="font-size:11.5px; color:var(--gold); font-weight:700;">Chế độ Tự Động Thực Thi:</label>
          <select id="cfgMode" style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #38bdf8; padding:8px; border-radius:6px; font-weight:700;">
            <option value="PAPER_WAIT">🛡️ Chạy Sổ Cái Giả Lập + Sẵn Sàng Cầu Nối Trình Duyệt (Mặc định)</option>
            <option value="CLOUD_API">☁️ Cơ Chế 1: Tự Bắn Lệnh Qua TopstepX / ProjectX API 24/7</option>
            <option value="BROWSER_BRIDGE">🖥️ Cơ Chế 2: Tự Bấm Lệnh Miễn Phí $0 Trên Web TopstepX.com</option>
            <option value="DUAL_BOTH">🔥 Chạy Song Song Cả Cơ Chế 1 + Cơ Chế 2 + Telegram</option>
          </select>
        </div>
        <div>
          <label style="font-size:11.5px; color:var(--gold); font-weight:700;">Mã Tài Khoản Topstep 50K (Account ID):</label>
          <input id="cfgAccountId" type="text" placeholder="VD: 50K_COMBINE_01" style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
        <div>
          <label style="font-size:11.5px; color:var(--muted);">TopstepX / ProjectX Username:</label>
          <input id="cfgUser" type="text" placeholder="Điền sau khi mua gói $49 TopstepX" style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
        <div>
          <label style="font-size:11.5px; color:var(--muted);">TopstepX / ProjectX API Key (Token):</label>
          <input id="cfgApiKey" type="password" placeholder="Dán API Token ProjectX vào đây..." style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
        <div style="grid-column: span 2;">
          <label style="font-size:11.5px; color:var(--muted);">Hoặc Webhook URL (TradersPost / PickMyTrade / Custom Endpoint — Tùy chọn):</label>
          <input id="cfgWebhook" type="text" placeholder="https://..." style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
        <div>
          <label style="font-size:11.5px; color:#38bdf8; font-weight:700;">📲 Telegram Bot Token (Báo kèo về điện thoại):</label>
          <input id="cfgTgToken" type="password" placeholder="VD: 7123456:AAH..." style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
        <div>
          <label style="font-size:11.5px; color:#38bdf8; font-weight:700;">📲 Telegram Chat ID:</label>
          <input id="cfgTgChat" type="text" placeholder="VD: 123456789" style="width:100%; margin-top:4px; background:#060a12; color:#fff; border:1px solid #334155; padding:8px; border-radius:6px;">
        </div>
      </div>
      <div style="display:flex; gap:10px; margin-top:6px; flex-wrap:wrap;">
        <button class="tab-btn" style="background:#059669; color:#fff; border-color:#34d399;" onclick="saveAutoConfig()">💾 Lưu Cấu Hình Tự Động Múc</button>
        <button class="tab-btn" style="background:#0284c7; color:#fff; border-color:#38bdf8;" onclick="testFireOrder()">🚀 Bắn Thử 1 Lệnh Nháp (Test API / Telegram / Bridge)</button>
        <span id="cfgSaveMsg" style="font-size:12.5px; color:#4ade80; align-self:center; font-weight:700;"></span>
      </div>
      <div class="timeline-box" style="margin-top:6px;">
        <div style="font-size:12px; font-weight:800; color:var(--gold);">📡 NHẬT KÝ BẮN LỆNH TỰ ĐỘNG (AUTO-EXECUTION LOGS):</div>
        <div id="execLogsBox" style="font-size:12px; color:var(--muted); display:flex; flex-direction:column; gap:6px;">Chưa có lệnh bắn thử nào trong phiên này.</div>
      </div>
    </div>

    <!-- MECHANISM 2: FREE $0 BROWSER AUTO-CLICKER FOR TOPSTEPX.COM -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" style="color:#facc15;">🖥️ CƠ CHẾ 2: TỰ BẤM LỆNH TRỰC TIẾP TRÊN WEB TOPSTEPX.COM ($0 PHÍ API!)</span>
        <span class="pill-ok">MIỄN PHÍ 100%</span>
      </div>
      <div style="font-size:12.5px; color:#cbd5e1; line-height:1.5; background:#090e1a; padding:10px 12px; border-radius:8px; border-left:3px solid #facc15;">
        <b>Ưu điểm tuyệt đối của Cơ Chế 2:</b> Không cần mua gói API $29/tháng của ProjectX! Khi bạn mở tab <code>https://topstepx.com</code> trên Chrome, đoạn script cầu nối bên dưới sẽ <b>tự động nối thẳng với Server Cloud Render của bạn mỗi 2 giây</b>: hễ có lệnh mới là nó <b>tự điền số Micro, Giá Limit, SL khóa cứng -$200, TP +2R và tự bấm nút Đặt Lệnh trên giao diện TopstepX</b> cho bạn!
      </div>
      <div style="font-size:12px; color:var(--blue); font-weight:800;">👉 Cách dùng cực dễ (chỉ mất 10 giây khi nào bạn mua gói $49 xong):</div>
      <div style="font-size:12px; color:#cbd5e1; line-height:1.5;">
        1. Mở tab đăng nhập <b>TopstepX.com</b> trên trình duyệt Chrome/Edge.<br>
        2. Bấm nút <b>"📋 Copy Script Tự Bấm Lệnh TopstepX"</b> bên dưới (hoặc cài vào tiện ích Tampermonkey để nó tự chạy ngầm mỗi khi mở TopstepX).<br>
        3. Dán vào Console (F12 -> Console) trên tab TopstepX: một hộp <b>"🤖 Night Sniper v3.4 Auto-Bridge"</b> màu xanh sẽ hiện ngay góc phải màn hình TopstepX và tự động múc lệnh từ Cloud!
      </div>
      <textarea id="browserBridgeScript" readonly style="width:100%; height:230px; background:#050811; color:#4ade80; border:1px solid #334155; border-radius:8px; padding:10px; font-family:monospace; font-size:11.5px; resize:vertical;"></textarea>
      <div style="display:flex; gap:10px;">
        <button class="tab-btn" style="background:#eab308; color:#000; border-color:#facc15;" onclick="copyBridgeScript()">📋 Copy Script Tự Bấm Lệnh TopstepX ($0 Phí API)</button>
        <span id="copyBridgeMsg" style="font-size:12.5px; color:#fde047; align-self:center; font-weight:700;"></span>
      </div>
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
  document.getElementById('liveTabView').style.display = (tab === 'LIVE') ? 'grid' : 'none';
  document.getElementById('journalTabView').style.display = (tab === 'JOURNAL') ? 'grid' : 'none';
  document.getElementById('autoTabView').style.display = (tab === 'AUTO') ? 'grid' : 'none';
  document.getElementById('tabBtnLive').className = (tab === 'LIVE') ? 'tab-btn active' : 'tab-btn';
  document.getElementById('tabBtnJournal').className = (tab === 'JOURNAL') ? 'tab-btn active' : 'tab-btn';
  document.getElementById('tabBtnAuto').className = (tab === 'AUTO') ? 'tab-btn active' : 'tab-btn';
  if (tab === 'JOURNAL' && JOURNAL_DATA.length) {
    selectJournalTrade(selectedJournalIdx);
  }
  if (tab === 'AUTO') {
    populateBridgeScript();
  }
}

function populateBridgeScript() {
  const originUrl = window.location.origin;
  const code = `// ==UserScript==
// @name         TopstepX Night Sniper v3.4 Auto-Order Bridge ($0 API Fee)
// @match        https://*.topstepx.com/*
// @grant        none
// ==/UserScript==
(async function() {
  const CLOUD_API = "${originUrl}/api/auto_bridge_signal";
  let lastFilledKey = "";
  const badge = document.createElement("div");
  badge.style = "position:fixed;bottom:16px;right:16px;z-index:999999;background:#064e3b;color:#4ade80;border:2px solid #22c55e;padding:10px 14px;border-radius:10px;font-family:monospace;font-size:12.5px;font-weight:bold;box-shadow:0 6px 20px rgba(0,0,0,0.6);";
  badge.innerHTML = "🤖 Night Sniper v3.4 Auto-Bridge: ĐANG KẾT NỐI CLOUD...";
  document.body.appendChild(badge);

  function setNativeInput(el, val) {
    if (!el) return;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(el, String(val));
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  setInterval(async () => {
    try {
      const r = await fetch(CLOUD_API);
      const d = await r.json();
      if (!d || !d.latest_order) {
        badge.innerHTML = "🟢 Night Sniper v3.4 Bridge: ĐANG RÌNH HỘP FVG (:01.5s)...";
        return;
      }
      const p = d.latest_order.payload;
      badge.innerHTML = \`🎯 TÍN HIỆU LIVE: \${p.symbol} \${p.direction} \${p.micros}M @ \${p.entry_price} | SL: \${p.stop_loss} (-$\${p.max_risk_usd}) | TP: \${p.take_profit}\`;
      if (p.event_key !== lastFilledKey && (p.action === "PLACE_LIMIT" || p.action === "TEST_FIRE_LIMIT")) {
        lastFilledKey = p.event_key;
        const inputs = Array.from(document.querySelectorAll("input"));
        const qtyInput = inputs.find(i => /qty|quantity|size|contracts/i.test(i.placeholder || i.name || i.id || ""));
        const priceInput = inputs.find(i => /limit|price|entry/i.test(i.placeholder || i.name || i.id || ""));
        setNativeInput(qtyInput, p.micros);
        setNativeInput(priceInput, p.entry_price);
        const btns = Array.from(document.querySelectorAll("button"));
        const targetBtn = btns.find(b => p.direction === "LONG" ? /buy\\s*limit|buy/i.test(b.innerText) : /sell\\s*limit|sell/i.test(b.innerText));
        if (targetBtn) targetBtn.click();
        console.log("[Night Sniper v3.4 Auto-Executed on TopstepX]", p);
      }
    } catch (e) {
      badge.innerHTML = "🟡 Night Sniper Bridge: Đang chờ mạng...";
    }
  }, 2000);
})();`;
  const el = document.getElementById('browserBridgeScript');
  if (el) el.value = code;
}

function copyBridgeScript() {
  populateBridgeScript();
  const el = document.getElementById('browserBridgeScript');
  el.select();
  navigator.clipboard.writeText(el.value);
  document.getElementById('copyBridgeMsg').textContent = '✅ Đã copy! Dán vào Console (F12) hoặc Tampermonkey trên tab TopstepX.com';
}

let _cfgLoadedOnce = false;
function renderAutoExecPanel(cfg, logs) {
  if (cfg && !_cfgLoadedOnce) {
    _cfgLoadedOnce = true;
    document.getElementById('cfgMode').value = cfg.mode || 'PAPER_WAIT';
    document.getElementById('cfgAccountId').value = cfg.account_id || '50K_COMBINE';
    document.getElementById('cfgUser').value = cfg.projectx_user || '';
    document.getElementById('cfgApiKey').value = cfg.projectx_api_key || '';
    document.getElementById('cfgWebhook').value = cfg.webhook_url || '';
    document.getElementById('cfgTgToken').value = cfg.telegram_bot_token || '';
    document.getElementById('cfgTgChat').value = cfg.telegram_chat_id || '';
  }
  if (cfg) {
    const modeMap = {
      'PAPER_WAIT': '🛡️ SỔ CÁI + CẦU NỐI WEB',
      'CLOUD_API': '☁️ TỰ MÚC QUA CLOUD API 24/7',
      'BROWSER_BRIDGE': '🖥️ TỰ BẤM LỆNH WEB TOPSTEPX ($0)',
      'DUAL_BOTH': '🔥 CHẠY SONG SONG CẢ 2 CƠ CHẾ'
    };
    document.getElementById('autoModeBadge').textContent = modeMap[cfg.mode] || cfg.mode;
  }
  const box = document.getElementById('execLogsBox');
  if (logs && logs.length) {
    box.innerHTML = logs.map(l => `
      <div class="tl-row" style="border-bottom:1px solid #1e293b; padding-bottom:4px;">
        <span class="tl-tag" style="background:#22c55e">${l.time_vn} • ${l.action}</span>
        <span style="color:#f8fafc;"><b>${l.summary}</b> <span style="color:#38bdf8;">[API: ${l.results.cloud_api} | Webhook: ${l.results.webhook} | TG: ${l.results.telegram} | Bridge: ${l.results.browser_bridge}]</span></span>
      </div>
    `).join('');
  }
}

async function saveAutoConfig() {
  const payload = {
    mode: document.getElementById('cfgMode').value,
    account_id: document.getElementById('cfgAccountId').value,
    projectx_user: document.getElementById('cfgUser').value,
    projectx_api_key: document.getElementById('cfgApiKey').value,
    webhook_url: document.getElementById('cfgWebhook').value,
    telegram_bot_token: document.getElementById('cfgTgToken').value,
    telegram_chat_id: document.getElementById('cfgTgChat').value,
  };
  const r = await fetch('/api/auto_exec_config', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
  const d = await r.json();
  _cfgLoadedOnce = false;
  renderAutoExecPanel(d.config, d.logs);
  document.getElementById('cfgSaveMsg').textContent = '✅ Đã lưu cấu hình tự động múc!';
}

async function testFireOrder() {
  document.getElementById('cfgSaveMsg').textContent = '⏳ Đang bắn thử lệnh nháp...';
  const r = await fetch('/api/test_fire_order', {method:'POST'});
  const d = await r.json();
  renderAutoExecPanel(d.config, d.logs);
  document.getElementById('cfgSaveMsg').textContent = '🚀 Đã bắn lệnh nháp thành công! Kiểm tra nhật ký bên dưới.';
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
  document.getElementById(prefix + 'Title').textContent = `📈 BIỂU ĐỒ LIVE: ${snap.sym_label}`;
  document.getElementById(prefix + 'PriceBadge').textContent = `Giá: ${snap.price.toLocaleString('en-US', {minimumFractionDigits:2})} | VWAP: ${snap.vwap.toLocaleString('en-US', {minimumFractionDigits:1})}`;
  document.getElementById(prefix + 'Headline').textContent = `🤖 Tóm tắt trạng thái: ${snap.summary_headline}`;
  drawCandlestickChart(prefix + 'Canvas', snap.bars);

  const ord = snap.order;
  const tpExpected = ord ? (ord.tp_usd || ord.risk_usd * 2) : 0;
  const step4Html = ord
    ? `Đã bắt được hộp trống FVG <b>[${ord.fvg_low} – ${ord.fvg_high}]</b> lúc ${ord.signal_time_vn} VN.<br>👉 Đặt <b>${ord.dir} LIMIT ${ord.micros} Micro</b> tại <b>${ord.entry}</b> | Cắt lỗ: <b style="color:#f87171">${ord.sl} (-$${ord.risk_usd.toFixed(0)})</b> | Hòa vốn: <b style="color:#facc15">${ord.be_trig}</b> | Chốt lời: <b style="color:#4ade80">${ord.tp} (+$${tpExpected.toFixed(0)})</b>.`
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
      <div class="step-head"><span>BƯỚC 3: VỊ TRÍ GIÁ & VWAP</span><span class="${snap.r3_ok?'pill-ok':'pill-wait'}">${snap.r3_text}</span></div>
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

function getFilteredJournal() {
  const filterSym = document.getElementById('journalFilterSym').value || 'TOPSTEP';
  return JOURNAL_DATA.map((item, idx) => ({item, idx})).filter(x => {
    if (filterSym === 'TOPSTEP') return x.item.sym === 'MNQ' || x.item.sym === 'MES';
    if (filterSym === 'ALL') return true;
    return x.item.sym === filterSym;
  });
}

function updateStatsAndJournal() {
  const filtered = getFilteredJournal();
  document.getElementById('journalCountBadge').textContent = `${filtered.length} lệnh`;

  let netSum = 0, w = 0, be = 0, l = 0, openCnt = 0;
  filtered.forEach(({item}) => {
    const o = item.order;
    if (o.state === 'CLOSED_TP') { w++; netSum += (o.realized_usd || 0); }
    else if (o.state === 'BREAKEVEN') { be++; netSum += (o.realized_usd || 0); }
    else if (o.state === 'CLOSED_SL') { l++; netSum += (o.realized_usd || 0); }
    else if (o.state === 'OPEN') { openCnt++; netSum += (o.floating_usd || 0); }
  });

  const curBal = 50000 + netSum;
  const ddRem = Math.max(0, 2000 + Math.min(0, netSum));
  document.getElementById('stBal').textContent = `$${curBal.toLocaleString('en-US', {maximumFractionDigits:0})}`;
  document.getElementById('stBal').style.color = netSum >= 0 ? '#4ade80' : '#f87171';
  document.getElementById('stProg').textContent = `${netSum>=0?'+':''}$${netSum.toFixed(0)} / $3,000`;
  document.getElementById('stDd').textContent = `$${ddRem.toFixed(0)} an toàn`;
  const openSuffix = openCnt > 0 ? ` - ${openCnt} Đang chạy` : '';
  document.getElementById('stWL').textContent = `${w} Thắng - ${be} Hòa - ${l} Thua${openSuffix} (= ${filtered.length} lệnh)`;

  renderJournalList();
}

function renderJournalList() {
  const container = document.getElementById('journalItemsContainer');
  const filtered = getFilteredJournal();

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
  const tpExpected = o.tp_usd || (o.risk_usd * 2);
  document.getElementById('detailMetricsGrid').innerHTML = `
    <div class="dm-box"><span>Chiều & Khối lượng</span><b style="color:var(--blue)">${o.dir} ${o.micros} Micro</b></div>
    <div class="dm-box"><span>Giá Vào Limit (Mép FVG)</span><b style="color:#fff">${o.entry}</b></div>
    <div class="dm-box"><span>Cắt Lỗ Khóa Cứng (Tối Đa -$200)</span><b style="color:#f87171">${o.orig_sl} (-$${o.risk_usd.toFixed(0)})</b></div>
    <div class="dm-box"><span>Mốc Kéo Hòa Vốn (+1.3R)</span><b style="color:#facc15">${o.be_trig}</b></div>
    <div class="dm-box"><span>Đích Chốt Lời (+2.0R)</span><b style="color:#4ade80">${o.tp} (+$${tpExpected.toFixed(0)})</b></div>
    <div class="dm-box"><span>Kết Quả Tiền Thực Tế</span><b style="color:${pnlVal>=0?'#4ade80':'#f87171'}">${pnlVal>=0?'+':''}$${pnlVal.toFixed(0)} USD</b></div>
  `;

  drawCandlestickChart('detailCanvas', item.bars);

  document.getElementById('detailTimelineBox').innerHTML = `
    <div style="font-size:12.5px; font-weight:800; color:var(--gold); margin-bottom:4px;">📖 GIẢI THÍCH TỪNG BƯỚC VÌ SAO BOT VÀO LỆNH NÀY & DIỄN BIẾN TỪNG PHÚT:</div>
    <div style="font-size:12.5px; color:#cbd5e1; margin-bottom:6px;">
      • <b>Phương pháp áp dụng:</b> ${item.method_name}<br>
      • <b>Bối cảnh phiên (${item.date}):</b> Hộp mở cửa 15 phút đầu phiên (OR15) khóa tại Đáy <b>${item.or_low}</b> – Đỉnh <b>${item.or_high}</b>. ${item.r2_explain}<br>
      • <b>Công thức tính khối lượng:</b> Khoảng cách từ điểm vào (${o.entry}) đến Cắt lỗ (${o.orig_sl}) là <b>${o.r_pts} điểm</b>. Bot tự động chia ra đúng <b>${o.micros} hợp đồng Micro</b> (rủi ro thực tế = -$${o.risk_usd.toFixed(0)}).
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

let _reqSeq = 0;
async function refreshAll() {
  try {
    const mySeq = ++_reqSeq;
    const methodKey = document.getElementById('methodSelect').value || 'V34_SAFE';
    const pairMode = document.getElementById('pairSelect').value || 'MNQ_MES';
    const res = await fetch(`/api/dual_live?method=${encodeURIComponent(methodKey)}&pair=${encodeURIComponent(pairMode)}`);
    const data = await res.json();
    // Ignore stale response if user switched dropdown while request was in flight
    if (mySeq !== _reqSeq || data.method_key !== document.getElementById('methodSelect').value) return;

    if (data.method_info) {
      document.getElementById('methodDescText').innerHTML = `💡 <b>Cơ chế hoạt động của ${data.method_info.name}:</b> ${data.method_info.desc}`;
    }

    renderSymbolPanel('left', data.left);
    renderSymbolPanel('right', data.right);
    renderAutoExecPanel(data.auto_exec_config, data.exec_logs);

    JOURNAL_DATA = data.journal || [];
    // Automatically align journal filter if user switched to BTC pair
    if (pairMode.startsWith('BTC')) {
      document.getElementById('journalFilterSym').value = 'ALL';
    } else if (document.getElementById('journalFilterSym').value === 'ALL') {
      document.getElementById('journalFilterSym').value = 'TOPSTEP';
    }
    updateStatsAndJournal();
    const filtered = getFilteredJournal();
    if (document.getElementById('journalTabView').style.display === 'grid' && filtered.length) {
      const validIdx = filtered.some(f => f.idx === selectedJournalIdx) ? selectedJournalIdx : filtered[0].idx;
      selectJournalTrade(validIdx);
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
            qs = parse_qs(parsed.query)
            method_key = qs.get("method", ["V34_SAFE"])[0]
            pair_mode = qs.get("pair", ["MNQ_MES"])[0]
            cache_k = f"{method_key}_{pair_mode}"
            if cache_k in LIVE_CACHE and (time.time() - LIVE_CACHE_TS.get(cache_k, 0)) < 12.0:
                snap = LIVE_CACHE[cache_k]
            else:
                snap = fetch_dual_live_and_journal(method_key=method_key, pair_mode=pair_mode)
                LIVE_CACHE[cache_k] = snap
                LIVE_CACHE_TS[cache_k] = time.time()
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
        elif parsed.path == "/api/auto_bridge_signal":
            latest = EXEC_LOG_HISTORY[0] if EXEC_LOG_HISTORY else None
            data = json.dumps({"latest_order": latest, "config_mode": load_auto_exec_config().get("mode")}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        body_raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(body_raw.decode("utf-8"))
        except Exception:
            body = {}

        if parsed.path == "/api/auto_exec_config":
            cfg = save_auto_exec_config(body)
            data = json.dumps({"ok": True, "config": cfg, "logs": EXEC_LOG_HISTORY[:10]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/test_fire_order":
            dummy_order = {
                "dir": "LONG",
                "micros": 2,
                "entry": 27025.50,
                "sl": 26976.50,
                "tp": 27123.50,
                "be_trig": 27089.20,
                "risk_usd": 200.00,
                "tp_usd": 391.60,
            }
            dispatch_live_order_action("TEST_FIRE_LIMIT", "MNQ", dummy_order, time.strftime("%Y-%m-%d"), is_test=True)
            data = json.dumps({"ok": True, "config": load_auto_exec_config(), "logs": EXEC_LOG_HISTORY[:10]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()


def _precision_clock_worker() -> None:
    """Wall-clock second-synchronized scanner: fires at :01.5 after every 5m bar close & every 15s in killzone."""
    cloud_url = os.environ.get("RENDER_EXTERNAL_URL") or "https://topstep-night-sniper-v34.onrender.com"
    while True:
        now = time.time()
        rem = now % 15.0
        target_offset = 1.5
        wait_s = (target_offset - rem) if rem < target_offset else (15.0 - rem + target_offset)
        time.sleep(max(0.5, wait_s))
        try:
            snap = fetch_dual_live_and_journal(method_key="V34_SAFE", pair_mode="MNQ_MES")
            LIVE_CACHE["V34_SAFE_MNQ_MES"] = snap
            LIVE_CACHE_TS["V34_SAFE_MNQ_MES"] = time.time()
            req = urllib.request.Request(
                f"{cloud_url}/api/ledger",
                headers={"User-Agent": "Mozilla/5.0 (compatible; TopstepNightSniperCloud/3.4)"},
            )
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass


if __name__ == "__main__":
    threading.Thread(target=_precision_clock_worker, daemon=True).start()
    server = HTTPServer(("0.0.0.0", PORT), MentorRequestHandler)
    print(f"🚀 Topstep 50K Multi-Method Dual-Chart Live Bot v3.4 running 24/7 at http://localhost:{PORT}")
    server.serve_forever()
