"""Topstep 50K Live Trading & Decision-Explainer Terminal — Night Sniper v3.4 (Gold Standard).

Locked Strategy:
- Method: Night Sniper v3.4 Chuẩn An Toàn (OR15 + 4x EMA + Session VWAP + FVG Limit)
- Markets: MNQ (NAS100) + MES (US500) with Strict Timestamp No-Overlap (MNQ priority) & 1-Loss Stop
- Hard Risk Lock: Max Stop Loss -$200.00/trade (rounded to 0.25 CME tick), Max 6 Micros, BE +1.5R, TP +2.5R, EOD Flatten 15:45 NY.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import yfinance as yf

from src.data_loader import DATA_DIR
from src.ict_detectors import compute_indicators, detect_fvg_at

PORT = int(os.environ.get("PORT", "8765"))
REPO_ROOT = Path(__file__).resolve().parent
AUTO_SELF_UPDATE = os.environ.get("AUTO_SELF_UPDATE", "").strip() == "1"
IS_CLOUD_ENV = (
    os.environ.get("RENDER", "").strip().lower() == "true"
    or bool(os.environ.get("RENDER_SERVICE_ID") or os.environ.get("RENDER_INSTANCE_ID"))
)
LEDGER_PATH = DATA_DIR / "live_forward_test_log.json"
EXEC_CONFIG_PATH = DATA_DIR / "topstepx_auto_exec_config.json"
DISPATCHED_PATH = DATA_DIR / "dispatched_events.json"

LIVE_CACHE: dict = {}
LIVE_CACHE_TS: dict = {}
RAW_DF_CACHE: dict = {}
RAW_DF_TS: dict = {}
HIST_DF_CACHE: dict = {}
HIST_DF_TS: dict = {}
PAST_DAY_SCAN_CACHE: dict = {}
EXEC_LOG_HISTORY: list[dict] = []
PROJECTX_SESSION_CACHE: dict = {"token": "", "ts": 0.0, "contracts": {}, "contracts_ts": 0.0, "active_orders": {}}
SYSTEM_HEALTH: dict = {
    "started_ts": time.time(),
    "last_ok_ts": 0.0,
    "consecutive_errors": 0,
    "last_error": "",
    "data_blind_alerted": False,
    "home_node_last_ping_ts": 0.0,
    "home_node_last_date": "",
    "home_node_mode": "",
    "home_node_paused_date": "",
}
NEWS_CALENDAR_CACHE: dict = {"ts": 0.0, "raw": []}


def _atomic_write_text(path: Path, text: str) -> None:
    """Write via sibling temp file + atomic replace so mid-write power loss cannot corrupt JSON state."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    tmp_path.replace(path)


def _load_dispatched_events() -> set[str]:
    if DISPATCHED_PATH.exists():
        try:
            items = json.loads(DISPATCHED_PATH.read_text(encoding="utf-8"))
            if isinstance(items, list):
                return set(str(x) for x in items[-300:])
        except Exception:
            pass
    return set()


def _save_dispatched_events(events: set[str]) -> None:
    try:
        trimmed = sorted(events)[-300:]
        _atomic_write_text(DISPATCHED_PATH, json.dumps(trimmed, indent=2))
    except Exception:
        pass


DISPATCHED_EVENTS: set[str] = _load_dispatched_events()


def _round_tick(price: float, tick: float = 0.25) -> float:
    """Round price strictly to the CME futures minimum tick increment (0.25 for MNQ & MES)."""
    return round(round(float(price) / tick) * tick, 2)


def load_auto_exec_config() -> dict:
    """Load TopstepX execution config (Telegram + Local Mac/Chromebook ProjectX Gateway API + Cloud IP protection)."""
    default_cfg = {
        "mode": os.environ.get("TOPSTEPX_MODE", "TELEGRAM_MANUAL"),  # TELEGRAM_MANUAL | LOCAL_PROJECTX_API
        "projectx_api_base": os.environ.get("TOPSTEPX_API_URL", "https://api.topstepx.com"),
        "projectx_user": os.environ.get("TOPSTEPX_USER", ""),
        "projectx_api_key": os.environ.get("TOPSTEPX_API_KEY", ""),
        "account_id": os.environ.get("TOPSTEPX_ACCOUNT_ID", ""),
        "telegram_bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": os.environ.get("TELEGRAM_CHAT_ID", ""),
        "paused_date": "",
    }
    if EXEC_CONFIG_PATH.exists():
        try:
            saved = json.loads(EXEC_CONFIG_PATH.read_text(encoding="utf-8"))
            for k, v in saved.items():
                if v is not None and (v != "" or k == "paused_date"):
                    default_cfg[k] = v
        except Exception:
            pass
    return default_cfg


def save_auto_exec_config(new_cfg: dict) -> dict:
    cfg = load_auto_exec_config()
    for k in ("mode", "projectx_api_base", "projectx_user", "projectx_api_key", "account_id", "telegram_bot_token", "telegram_chat_id", "paused_date"):
        if k in new_cfg:
            cfg[k] = new_cfg[k]
    try:
        _atomic_write_text(EXEC_CONFIG_PATH, json.dumps(cfg, indent=2, ensure_ascii=False))
    except Exception:
        pass
    return cfg


def _projectx_post(base_url: str, path: str, body: dict, token: str = "") -> dict:
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "TopstepNightSniper/3.4"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _px_check_ok(res: dict, context: str) -> dict:
    """Validate ProjectX API logical response (`success` & `errorCode == 0`)."""
    if res.get("success") is False or int(res.get("errorCode", 0) or 0) != 0:
        raise RuntimeError(f"{context} rejected (code={res.get('errorCode')}): {res.get('errorMessage') or res}")
    return res


def _get_projectx_jwt_and_contract(cfg: dict, sym: str) -> tuple[str, str]:
    """Authenticate via POST /api/Auth/loginKey (JWT) & resolve active front-month contractId via /api/Contract/search."""
    base = cfg.get("projectx_api_base", "https://api.topstepx.com")
    now = time.time()
    token = PROJECTX_SESSION_CACHE.get("token", "")
    if not token or (now - PROJECTX_SESSION_CACHE.get("ts", 0.0)) > 18 * 3600:
        auth_res = _px_check_ok(
            _projectx_post(base, "/api/Auth/loginKey", {"userName": cfg["projectx_user"], "apiKey": cfg["projectx_api_key"]}),
            "Auth/loginKey",
        )
        if not auth_res.get("token"):
            raise RuntimeError(f"Auth missing token: {auth_res}")
        token = auth_res["token"]
        PROJECTX_SESSION_CACHE["token"] = token
        PROJECTX_SESSION_CACHE["ts"] = now

    if (now - PROJECTX_SESSION_CACHE.get("contracts_ts", 0.0)) > 12 * 3600:
        PROJECTX_SESSION_CACHE["contracts"] = {}
        PROJECTX_SESSION_CACHE["contracts_ts"] = now

    contracts = PROJECTX_SESSION_CACHE["contracts"]
    if sym not in contracts:
        c_res = _projectx_post(base, "/api/Contract/search", {"searchText": sym, "live": False}, token=token)
        all_c = c_res.get("contracts") or []
        # Strictly prefer active front-month CME Micro contracts (activeContract=True & matching symbol)
        active_c = [
            c for c in all_c
            if c.get("activeContract") is True
            and (f"F.US.{sym}" in str(c.get("symbolId", "")).upper() or str(c.get("name", "")).upper().startswith(sym) or sym in str(c.get("id", "")).upper())
        ]
        pool = active_c or [c for c in all_c if sym in str(c.get("name", "")).upper() or sym in str(c.get("id", "")).upper()]
        if not pool:
            raise RuntimeError(f"Active front-month contract not found for {sym}")
        contracts[sym] = str(pool[0]["id"])
    return token, contracts[sym]


def fetch_projectx_accounts(cfg: dict | None = None) -> dict:
    """Query TopstepX active trading accounts via POST /api/Account/search (blocked on Cloud IP)."""
    if IS_CLOUD_ENV:
        return {"ok": False, "error": "BLOCKED_ON_CLOUD_IP: Vui lòng bấm kiểm tra trên máy Mac/Chromebook ở nhà!", "accounts": []}
    cfg = cfg or load_auto_exec_config()
    if not (cfg.get("projectx_user") and cfg.get("projectx_api_key")):
        return {"ok": False, "error": "Thiếu TopstepX Username hoặc API Key!", "accounts": []}
    try:
        base = cfg.get("projectx_api_base", "https://api.topstepx.com")
        auth_res = _px_check_ok(
            _projectx_post(base, "/api/Auth/loginKey", {"userName": cfg["projectx_user"], "apiKey": cfg["projectx_api_key"]}),
            "Auth/loginKey",
        )
        token = auth_res["token"]
        PROJECTX_SESSION_CACHE["token"] = token
        PROJECTX_SESSION_CACHE["ts"] = time.time()
        acc_res = _px_check_ok(_projectx_post(base, "/api/Account/search", {"onlyActiveAccounts": True}, token=token), "Account/search")
        accounts = acc_res.get("accounts") or []
        return {"ok": True, "accounts": accounts}
    except Exception as e:
        return {"ok": False, "error": str(e), "accounts": []}


def _send_telegram_text(cfg: dict, msg_text: str, force: bool = False) -> str:
    if IS_CLOUD_ENV and not force and os.environ.get("CLOUD_TELEGRAM_NOTIFY", "") != "1":
        return "SKIPPED_CLOUD_SILENT"
    if not (cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id")):
        return "SKIPPED"
    tg_url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
    for use_md in (True, False):
        try:
            body: dict = {"chat_id": cfg["telegram_chat_id"], "text": msg_text}
            if use_md:
                body["parse_mode"] = "Markdown"
            tg_data = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(tg_url, data=tg_data, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=8) as resp:
                return f"HTTP_{resp.status}"
        except urllib.error.HTTPError as e:
            if use_md and e.code == 400:
                continue  # Fallback to plain text if Markdown entity parsing fails
            return f"ERR: HTTP_{e.code}"
        except Exception as e:
            return f"ERR: {str(e)[:80]}"
    return "ERR: TELEGRAM_FAILED"


def run_exchange_eod_sweep(date_ny_str: str, reason: str = "EOD SWEEP 03:45 VN", key_prefix: str = "EOD_SWEEP") -> str:
    """Guaranteed exchange-level sweep (15:45 NY EOD or 13:55 NY FOMC guard): cancel working orders & flatten open positions."""
    if IS_CLOUD_ENV:
        return "SKIPPED_CLOUD_IP"
    sweep_key = f"{key_prefix}_{date_ny_str}"
    if sweep_key in DISPATCHED_EVENTS:
        return "ALREADY_SWEPT"
    cfg = load_auto_exec_config()
    if cfg.get("mode") != "LOCAL_PROJECTX_API" or not (cfg.get("projectx_api_key") and cfg.get("projectx_user") and cfg.get("account_id")):
        return "SKIPPED_NOT_API_MODE"
    DISPATCHED_EVENTS.add(sweep_key)
    _save_dispatched_events(DISPATCHED_EVENTS)
    try:
        token, _ = _get_projectx_jwt_and_contract(cfg, "MNQ")
        base = cfg.get("projectx_api_base", "https://api.topstepx.com")
        acct_id = int(cfg["account_id"])
        cancelled, closed = [], []
        open_res = _px_check_ok(_projectx_post(base, "/api/Order/searchOpen", {"accountId": acct_id}, token=token), "Order/searchOpen")
        for wo in (open_res.get("orders") or []):
            _px_check_ok(_projectx_post(base, "/api/Order/cancel", {"accountId": acct_id, "orderId": wo["id"]}, token=token), "Order/cancel")
            cancelled.append(str(wo["id"]))
        pos_res = _px_check_ok(_projectx_post(base, "/api/Position/searchOpen", {"accountId": acct_id}, token=token), "Position/searchOpen")
        for wp in (pos_res.get("positions") or []):
            cid = str(wp.get("contractId"))
            _px_check_ok(_projectx_post(base, "/api/Position/closeContract", {"accountId": acct_id, "contractId": cid}, token=token), "Position/closeContract")
            closed.append(cid)
        if cancelled or closed:
            _send_telegram_text(cfg, f"🧹 *[{reason}]* Đã tự động dọn sạch sàn TopstepX: Hủy `{len(cancelled)}` lệnh chờ, đóng `{len(closed)}` vị thế.")
        return f"SWEPT_C{len(cancelled)}_P{len(closed)}"
    except Exception as e:
        _send_telegram_text(cfg, f"⚠️ *[CẢNH BÁO {reason}]* Lỗi khi quét đóng lệnh trên sàn: `{str(e)[:120]}` — Vui lòng kiểm tra TopstepX!")
        return f"ERR: {str(e)[:80]}"


FOMC_OFFICIAL_DATES = {
    "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28",
    "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17",
}


def fetch_today_red_news(date_ny_str: str | None = None) -> dict:
    """Fetch USD High-Impact macro calendar (FOMC/CPI/PPI/NFP) with 6h disk cache, 30m 429 backoff, and official FOMC dates."""
    target_date = date_ny_str or pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
    now = time.time()
    cache_path = DATA_DIR / "ff_calendar_cache.json"
    raw_items = NEWS_CALENDAR_CACHE.get("raw") or []
    cache_age = now - float(NEWS_CALENDAR_CACHE.get("ts", 0.0))

    if not raw_items and cache_path.exists():
        try:
            disk_obj = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(disk_obj, dict) and isinstance(disk_obj.get("raw"), list) and (now - float(disk_obj.get("ts", 0.0))) < 21600.0:
                raw_items = disk_obj["raw"]
                NEWS_CALENDAR_CACHE["raw"] = raw_items
                NEWS_CALENDAR_CACHE["ts"] = float(disk_obj["ts"])
                cache_age = now - float(disk_obj["ts"])
        except Exception:
            pass

    feed_ok = bool(raw_items) and cache_age < 21600.0
    in_err_backoff = (now - float(NEWS_CALENDAR_CACHE.get("last_err_ts", 0.0))) < 1800.0
    if not feed_ok and not in_err_backoff:
        try:
            req = urllib.request.Request(
                "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
                if isinstance(parsed, list):
                    raw_items = parsed
                    NEWS_CALENDAR_CACHE["raw"] = raw_items
                    NEWS_CALENDAR_CACHE["ts"] = now
                    NEWS_CALENDAR_CACHE["last_err_ts"] = 0.0
                    feed_ok = True
                    try:
                        _atomic_write_text(cache_path, json.dumps({"ts": now, "raw": raw_items}))
                    except Exception:
                        pass
        except Exception:
            NEWS_CALENDAR_CACHE["last_err_ts"] = now
            feed_ok = bool(raw_items)

    events: list[dict] = []
    has_fomc = target_date in FOMC_OFFICIAL_DATES
    for ev in raw_items:
        if ev.get("country") != "USD" or ev.get("impact") != "High":
            continue
        ev_date_raw = str(ev.get("date") or "")
        if not ev_date_raw:
            continue
        try:
            ts = pd.Timestamp(ev_date_raw)
            ts_ny = ts.tz_localize("America/New_York") if ts.tzinfo is None else ts.tz_convert("America/New_York")
            if ts_ny.strftime("%Y-%m-%d") != target_date:
                continue
            t_ny = ts_ny.strftime("%H:%M")
            t_vn = ts_ny.tz_convert("Asia/Ho_Chi_Minh").strftime("%H:%M")
        except Exception:
            continue
        title = str(ev.get("title") or "").strip()
        low_title = title.lower()
        if "fomc" in low_title or "federal funds rate" in low_title:
            has_fomc = True
        events.append({"time_ny": t_ny, "time_vn": t_vn, "title": title})

    if target_date in FOMC_OFFICIAL_DATES and not any("fomc" in e["title"].lower() or "federal funds rate" in e["title"].lower() for e in events):
        ts_fomc_ny = pd.Timestamp(f"{target_date} 14:00:00", tz="America/New_York")
        events.append({
            "time_ny": "14:00",
            "time_vn": ts_fomc_ny.tz_convert("Asia/Ho_Chi_Minh").strftime("%H:%M"),
            "title": "FOMC Rate Decision (Official Fed)",
        })

    summary = ", ".join(f"{e['time_vn']} VN {e['title']}" for e in events[:3])
    if len(events) > 3:
        summary += f" (+{len(events) - 3} tin)"
    return {
        "ok": feed_ok or has_fomc,
        "date_ny": target_date,
        "events": events,
        "has_fomc": has_fomc,
        "summary": summary,
    }


def dispatch_live_order_action(action_type: str, sym: str, order_dict: dict, date_str: str, is_test: bool = False) -> dict:
    """Send ProjectX order (from local home IP only, with exchange duplicate lock & response validation) + Telegram report."""
    cfg = load_auto_exec_config()
    # Deduplicate by stable signal_ts (prevents Yahoo graft 0.25-tick basis drift from re-firing duplicate alerts/orders!)
    sig_id = str(order_dict.get("signal_ts") or f"{order_dict.get('entry')}_{order_dict.get('orig_sl', order_dict.get('sl'))}")
    event_key = f"{date_str}_{sym}_{action_type}_{sig_id}"
    if not is_test and event_key in DISPATCHED_EVENTS:
        return {"status": "ALREADY_DISPATCHED", "event_key": event_key}

    # If user paused trading for tonight (e.g. FOMC/CPI news night), block new PLACE_LIMIT cleanly
    today_ny_str = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
    is_paused_tonight = (not is_test) and (cfg.get("paused_date") == today_ny_str)
    if action_type == "PLACE_LIMIT" and is_paused_tonight:
        pause_key = f"{event_key}_PAUSED"
        if pause_key not in DISPATCHED_EVENTS:
            DISPATCHED_EVENTS.add(pause_key)
            _save_dispatched_events(DISPATCHED_EVENTS)
            tg_res = _send_telegram_text(cfg, f"⏸️ *[ĐANG TẠM NGHỈ ĐÊM NAY]* Bỏ qua kèo `{sym} {order_dict.get('dir')}` vì bạn đang bật khóa né tin bão.")
            return {"status": "PAUSED_TONIGHT", "event_key": event_key, "telegram": tg_res}
        return {"status": "PAUSED_TONIGHT", "event_key": event_key}

    if not is_test:
        DISPATCHED_EVENTS.add(event_key)
        _save_dispatched_events(DISPATCHED_EVENTS)

    entry_p = _round_tick(float(order_dict.get("entry", 0.0)))
    sl_p = _round_tick(float(order_dict.get("sl", 0.0)))
    tp_p = _round_tick(float(order_dict.get("tp", 0.0)))
    be_p = _round_tick(float(order_dict.get("be_trig", 0.0)))
    sl_ticks = max(1, int(round(abs(entry_p - sl_p) / 0.25)))
    tp_ticks = max(1, int(round(abs(tp_p - entry_p) / 0.25)))

    payload = {
        "event_key": event_key,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "action": action_type,
        "symbol": sym,
        "account_id": cfg.get("account_id", ""),
        "direction": order_dict.get("dir", "LONG"),
        "order_type": "LIMIT",
        "micros": int(order_dict.get("micros", 1)),
        "entry_price": entry_p,
        "stop_loss": sl_p,
        "take_profit": tp_p,
        "breakeven_trigger": be_p,
        "sl_ticks": sl_ticks,
        "tp_ticks": tp_ticks,
        "max_risk_usd": float(order_dict.get("risk_usd", 200.0)),
        "expected_tp_usd": float(order_dict.get("tp_usd", 500.0)),
        "strategy": "Night_Sniper_v3.4_Safe_200SL",
    }

    results = {"event_key": event_key, "mode": cfg["mode"], "projectx_api": "SKIPPED_MANUAL_MODE", "telegram": "SKIPPED"}
    px_tg_line = "ℹ️ Chế độ: Báo Telegram -> Bạn tự nhập 5s trên TopstepX"

    # Official ProjectX Gateway API execution — STRICTLY BLOCKED ON CLOUD/VPS IP to obey Topstep's Personal Device rule
    if cfg.get("mode") == "LOCAL_PROJECTX_API":
        if IS_CLOUD_ENV:
            results["projectx_api"] = "BLOCKED_ON_CLOUD_IP"
            px_tg_line = "🔒 Cloud Render: Đã khóa bắn API (chỉ trạm Chromebook/Mac ở nhà mới được phép bắn lệnh)"
        elif is_test:
            results["projectx_api"] = "TEST_DRY_RUN_VALIDATED"
            px_tg_line = "✅ Test kết nối thành công (Sẵn sàng Auto-API tại nhà)"
        elif cfg.get("projectx_api_key") and cfg.get("projectx_user") and cfg.get("account_id"):
            try:
                token, contract_id = _get_projectx_jwt_and_contract(cfg, sym)
                base = cfg.get("projectx_api_base", "https://api.topstepx.com")
                acct_id = int(cfg["account_id"])
                day_sym_key = f"{date_str}_{sym}"
                if action_type == "PLACE_LIMIT":
                    # Exchange-Level Safety Lock: inspect live working orders & open positions BEFORE placing!
                    open_o = _px_check_ok(_projectx_post(base, "/api/Order/searchOpen", {"accountId": acct_id}, token=token), "Order/searchOpen")
                    open_p = _px_check_ok(_projectx_post(base, "/api/Position/searchOpen", {"accountId": acct_id}, token=token), "Position/searchOpen")
                    if (open_o.get("orders") or []) or (open_p.get("positions") or []):
                        results["projectx_api"] = "BLOCKED_EXISTING_EXCHANGE_ORDER_OR_POS"
                        px_tg_line = "🛡️ Đã chặn đặt trùng: Tài khoản TopstepX đang có lệnh/vị thế mở!"
                    else:
                        order_body = {
                            "accountId": acct_id,
                            "contractId": contract_id,
                            "type": 1,  # Limit
                            "side": 0 if payload["direction"] == "LONG" else 1,
                            "size": payload["micros"],
                            "limitPrice": entry_p,
                            "stopLossBracket": {"ticks": sl_ticks, "type": 4},
                            "takeProfitBracket": {"ticks": tp_ticks, "type": 1},
                            "customTag": event_key[:40],
                        }
                        res_px = _px_check_ok(_projectx_post(base, "/api/Order/place", order_body, token=token), "Order/place")
                        oid = res_px.get("orderId")
                        if oid:
                            PROJECTX_SESSION_CACHE["active_orders"][day_sym_key] = oid
                        results["projectx_api"] = f"OK_ORDER_{oid}"
                        px_tg_line = f"✅ ĐÃ ĐẶT LÊN SÀN TOPSTEPX (`Order #{oid}`)"
                elif action_type == "MOVE_SL_BREAKEVEN":
                    open_res = _px_check_ok(_projectx_post(base, "/api/Order/searchOpen", {"accountId": acct_id}, token=token), "Order/searchOpen")
                    moved_ids = []
                    for wo in (open_res.get("orders") or []):
                        if str(wo.get("contractId")) == contract_id and int(wo.get("type", 0)) in (4, 5):
                            _px_check_ok(_projectx_post(base, "/api/Order/modify", {"accountId": acct_id, "orderId": wo["id"], "stopPrice": sl_p}, token=token), "Order/modify")
                            moved_ids.append(str(wo["id"]))
                    if moved_ids:
                        results["projectx_api"] = f"MOVED_BE_{','.join(moved_ids)}"
                        px_tg_line = f"🛡️ ĐÃ DỜI SL VỀ HÒA VỐN TRÊN SÀN (`{results['projectx_api']}`)"
                    else:
                        pos_res = _px_check_ok(_projectx_post(base, "/api/Position/searchOpen", {"accountId": acct_id}, token=token), "Position/searchOpen")
                        open_pos = [wp for wp in (pos_res.get("positions") or []) if str(wp.get("contractId")) == contract_id]
                        if not open_pos:
                            results["projectx_api"] = "CLOSED_BEFORE_BE"
                            px_tg_line = "ℹ️ Vị thế đã chốt xong trên sàn trước nhịp kéo Hòa vốn"
                        else:
                            pos_sz = abs(int(open_pos[0].get("size", payload["micros"]) or payload["micros"]))
                            stop_body = {
                                "accountId": acct_id,
                                "contractId": contract_id,
                                "type": 4,
                                "side": 1 if payload["direction"] == "LONG" else 0,
                                "size": pos_sz,
                                "stopPrice": sl_p,
                                "customTag": f"BE_{event_key}"[:40],
                            }
                            res_be_stop = _px_check_ok(_projectx_post(base, "/api/Order/place", stop_body, token=token), "Order/place(BE_STOP)")
                            be_oid = res_be_stop.get("orderId")
                            results["projectx_api"] = f"PLACED_BE_STOP_{be_oid}"
                            px_tg_line = f"🛡️ ĐÃ ĐẶT BỔ SUNG STOP HÒA VỐN (`Order #{be_oid}` @ `{sl_p:.2f}`)"
                elif action_type == "ORDER_EXPIRED":
                    cancelled = []
                    open_res = _px_check_ok(_projectx_post(base, "/api/Order/searchOpen", {"accountId": acct_id}, token=token), "Order/searchOpen")
                    for wo in (open_res.get("orders") or []):
                        if str(wo.get("contractId")) == contract_id:
                            _px_check_ok(_projectx_post(base, "/api/Order/cancel", {"accountId": acct_id, "orderId": wo["id"]}, token=token), "Order/cancel")
                            cancelled.append(str(wo["id"]))
                    results["projectx_api"] = f"CANCELLED_{','.join(cancelled) if cancelled else 'NONE'}"
                    px_tg_line = f"⌛ ĐÃ HỦY LỆNH CHỜ HẾT HẠN TRÊN SÀN (`{results['projectx_api']}`)"
                elif action_type in ("ORDER_CLOSED_TP", "ORDER_CLOSED_SL", "ORDER_BREAKEVEN"):
                    open_res = _px_check_ok(_projectx_post(base, "/api/Order/searchOpen", {"accountId": acct_id}, token=token), "Order/searchOpen")
                    for wo in (open_res.get("orders") or []):
                        if str(wo.get("contractId")) == contract_id:
                            _px_check_ok(_projectx_post(base, "/api/Order/cancel", {"accountId": acct_id, "orderId": wo["id"]}, token=token), "Order/cancel")
                    pos_res = _px_check_ok(_projectx_post(base, "/api/Position/searchOpen", {"accountId": acct_id}, token=token), "Position/searchOpen")
                    for wp in (pos_res.get("positions") or []):
                        if str(wp.get("contractId")) == contract_id:
                            _px_check_ok(_projectx_post(base, "/api/Position/closeContract", {"accountId": acct_id, "contractId": contract_id}, token=token), "Position/closeContract")
                    results["projectx_api"] = f"CLEANED_{action_type}"
                    px_tg_line = f"🏁 ĐÃ DỌN SẠCH LỆNH TRÊN SÀN (`{action_type}`)"
                else:
                    results["projectx_api"] = f"LOGGED_{action_type}"
            except Exception as e:
                err_txt = str(e)
                if "position brackets" in err_txt.lower() or "brackets cannot be used" in err_txt.lower():
                    err_txt += " -> Bắt buộc vào TopstepX Settings > Risk Settings > Switch to Auto OCO Brackets!"
                results["projectx_api"] = f"ERR: {err_txt[:180]}"
                px_tg_line = f"❌ *CẢNH BÁO LỖI BẮN LỆNH TOPSTEPX:* `{err_txt[:180]}`"
        else:
            results["projectx_api"] = "MISSING_CREDENTIALS"
            px_tg_line = "❌ *THIẾU THÔNG TIN API:* Chưa điền đủ Account ID / Username / API Key!"

    # Auto-detect Telegram chat_id if bot token is saved and user already pressed Start on @topsteptrade_bot
    if cfg.get("telegram_bot_token") and not cfg.get("telegram_chat_id"):
        try:
            upd_url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/getUpdates"
            upd = json.loads(urllib.request.urlopen(upd_url, timeout=6).read().decode("utf-8"))
            for item in reversed(upd.get("result", [])):
                chat_obj = (item.get("message") or item.get("my_chat_member") or {}).get("chat", {})
                if chat_obj.get("id"):
                    cfg = save_auto_exec_config({"telegram_chat_id": str(chat_obj["id"])})
                    break
        except Exception:
            pass

    # Instant Telegram Push Notification (always includes real ProjectX exchange result!)
    is_graft_est = bool(order_dict.get("is_grafted"))
    graft_note = "\n• ⚠️ _Giá ước tính từ Index+Basis (Yahoo Futures trễ 10p — đối chiếu mép FVG trên TopstepX)_" if is_graft_est else ""
    if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
        node_tag = "☁️ CLOUD" if IS_CLOUD_ENV else "🏠 TRẠM NHÀ"
        dir_vi = "MUA (BUY LIMIT)" if payload["direction"] == "LONG" else "BÁN (SELL LIMIT)"
        msg = (
            f"🎯 *[{node_tag}] TOPSTEP 50K NIGHT SNIPER v3.4*\n"
            f"• Trạng thái: `{action_type}`\n"
            f"• Mã: *{sym}* | Lệnh: *{dir_vi} {payload['micros']} Micro*\n"
            f"• Giá vào Limit: `{entry_p:.2f}`\n"
            f"• Cắt lỗ khóa cứng: `{sl_p:.2f}` (`-${payload['max_risk_usd']:.0f}` | `{sl_ticks}` ticks)\n"
            f"• Mốc kéo Hòa vốn (+1.5R): `{be_p:.2f}`\n"
            f"• Chốt lời (+2.5R): `{tp_p:.2f}` (`+${payload['expected_tp_usd']:.0f}` | `{tp_ticks}` ticks)\n"
            f"• Sàn TopstepX: {px_tg_line}{graft_note}"
        )
        results["telegram"] = _send_telegram_text(cfg, msg, force=is_test)

    log_entry = {
        "time_vn": pd.Timestamp.now(tz="Asia/Ho_Chi_Minh").strftime("%H:%M:%S"),
        "action": action_type,
        "sym": sym,
        "summary": f"{sym} {payload['direction']} {payload['micros']}M @ {entry_p:.2f} (SL: {sl_p:.2f} [-${payload['max_risk_usd']:.0f}] | TP: {tp_p:.2f})",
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


def _dl_yf_bars(ticker: str, period: str) -> pd.DataFrame:
    raw = yf.download(tickers=ticker, period=period, interval="5m", auto_adjust=False, progress=False, prepost=True)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [str(c[0]).lower() for c in raw.columns]
    else:
        raw.columns = [str(c).lower() for c in raw.columns]
    df = raw[["open", "high", "low", "close", "volume"]].dropna().copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC").tz_convert("America/New_York")
    else:
        df.index = df.index.tz_convert("America/New_York")
    return df


def _dl_projectx_live_bars(sym: str) -> pd.DataFrame | None:
    """When LOCAL_PROJECTX_API credentials exist on home Mac/Chromebook, pull exact 0-delay 5m bars from TopstepX."""
    if IS_CLOUD_ENV:
        return None
    cfg = load_auto_exec_config()
    if cfg.get("mode") != "LOCAL_PROJECTX_API" or not (cfg.get("projectx_api_key") and cfg.get("projectx_user")):
        return None
    try:
        token, contract_id = _get_projectx_jwt_and_contract(cfg, sym)
        base = cfg.get("projectx_api_base", "https://api.topstepx.com")
        now_utc = pd.Timestamp.now(tz="UTC")
        start_utc = (now_utc - pd.Timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_utc = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars: list = []
        for is_live_feed in (False, True):
            try:
                res = _projectx_post(
                    base,
                    "/api/History/retrieveBars",
                    {
                        "contractId": contract_id,
                        "live": is_live_feed,
                        "startTime": start_utc,
                        "endTime": end_utc,
                        "unit": 2,
                        "unitNumber": 5,
                        "limit": 900,
                        "includePartialBar": True,
                    },
                    token=token,
                )
                bars = res.get("bars") or []
                if bars:
                    break
            except Exception:
                continue
        if not bars:
            return None
        df_px = pd.DataFrame(bars)
        ts_col = "t" if "t" in df_px.columns else ("timestamp" if "timestamp" in df_px.columns else None)
        if not ts_col:
            return None
        df_px.index = pd.to_datetime(df_px[ts_col], utc=True).dt.tz_convert("America/New_York")
        rename_map = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
        df_px = df_px.rename(columns=rename_map)[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
        return df_px
    except Exception:
        return None


def _get_symbol_df(ticker: str) -> pd.DataFrame:
    """Fast split-cache: download 60d history once/hour + 2d live tail, hardened ^NDX/^GSPC graft, and optional ProjectX 0-delay bars."""
    now = time.time()
    if ticker in RAW_DF_CACHE and (now - RAW_DF_TS.get(ticker, 0)) < 12.0:
        return RAW_DF_CACHE[ticker]

    try:
        if ticker not in HIST_DF_CACHE or (now - HIST_DF_TS.get(ticker, 0)) > 3600.0:
            hist_df = _dl_yf_bars(ticker, "60d")
            hist_df = hist_df[hist_df.index >= pd.Timestamp("2026-10-08", tz="America/New_York")]
            HIST_DF_CACHE[ticker] = hist_df
            HIST_DF_TS[ticker] = now

        base_hist = HIST_DF_CACHE[ticker]
        tail_df = _dl_yf_bars(ticker, "5d")
        df = pd.concat([base_hist, tail_df])
        df = df[~df.index.duplicated(keep="last")].sort_index()
        df = df[df.index >= pd.Timestamp("2026-10-08", tz="America/New_York")]
        if df.empty:
            raise RuntimeError(f"Empty Yahoo bars returned for {ticker}")
        df["is_grafted"] = False

        # If running on home Mac/Chromebook with ProjectX API enabled, overlay genuine 0-delay CME TopstepX bars
        short_sym = "MNQ" if "NQ" in ticker else "MES"
        px_bars = _dl_projectx_live_bars(short_sym)
        if px_bars is not None and len(px_bars) > 0:
            px_bars = px_bars.copy()
            px_bars["is_grafted"] = False
            latest_px_date = px_bars.index[-1].date()
            if (px_bars.index.date == latest_px_date).sum() >= 6:
                df = df[df.index.date != latest_px_date]
            df = pd.concat([df, px_bars])
            df = df[~df.index.duplicated(keep="last")].sort_index()
        else:
            # Eliminate 10-minute free Yahoo CME delay using completed RTH bars basis & sanity-checked cash graft
            rt_map = {"NQ=F": "^NDX", "ES=F": "^GSPC"}
            if ticker in rt_map and len(df) >= 15:
                try:
                    ix = _dl_yf_bars(rt_map[ticker], "5d")
                    if ix is not None and not ix.empty:
                        now_ny = pd.Timestamp.now(tz="America/New_York")
                        last_fut_ts = df.index[-1]
                        target_date = now_ny.date()
                        common = df.index.intersection(ix.index)
                        same_day_common = common[common.date == target_date]
                        basis_pool = same_day_common[:-1] if len(same_day_common) >= 6 else (common[:-1] if len(common) >= 6 else common)
                        if len(basis_pool) >= 4:
                            basis = float((df.loc[basis_pool, "close"] - ix.loc[basis_pool, "close"]).tail(12).median())
                            ref_px = max(1.0, float(df["close"].iloc[-1]))
                            if math.isfinite(basis) and abs(basis) < ref_px * 0.05:
                                if (now_ny - last_fut_ts) < pd.Timedelta(minutes=25) and len(ix[ix.index >= last_fut_ts]) > 0:
                                    df = df.iloc[:-1]
                                ix_hm = ix.index.hour * 100 + ix.index.minute
                                newer = ix[(ix.index > df.index[-1]) & (ix.index.date == target_date) & (ix_hm >= 930) & (ix_hm <= 1600)].copy()
                                if len(newer) > 0:
                                    med_fut_vol = float(df["volume"].tail(12).median()) or 10000.0
                                    for col in ("open", "high", "low", "close"):
                                        newer[col] = ((newer[col] + basis) * 4.0).round() / 4.0
                                    newer["volume"] = med_fut_vol
                                    newer["is_grafted"] = True
                                    df = pd.concat([df, newer])
                except Exception:
                    pass

        df_prep = prepare_session_dataframe(df)
        RAW_DF_CACHE[ticker] = df_prep
        RAW_DF_TS[ticker] = now
        SYSTEM_HEALTH["last_ok_ts"] = now
        SYSTEM_HEALTH["last_error"] = ""
        return df_prep
    except Exception as e:
        SYSTEM_HEALTH["last_error"] = f"{ticker}: {str(e)[:120]}"
        SYSTEM_HEALTH["consecutive_errors"] = int(SYSTEM_HEALTH.get("consecutive_errors", 0)) + 1
        if ticker in RAW_DF_CACHE and (now - RAW_DF_TS.get(ticker, 0)) < 300.0:
            return RAW_DF_CACHE[ticker]
        raise


def _scan_day_session(day_df: pd.DataFrame, last_day, ticker: str, pt_val: float, short_sym: str, sym_label: str, method_key: str = "V34_SAFE", is_live_today: bool = False) -> dict:
    """Run selected strategy method on a single trading day's 5m DataFrame."""
    m_cfg = METHODS_META.get(method_key, METHODS_META["V34_SAFE"])
    risk_budget = float(m_cfg["risk_usd"])
    max_micros = int(m_cfg["max_micros"])
    mode = m_cfg["mode"]
    is_247 = "BTC" in ticker
    now_ny = pd.Timestamp.now(tz="America/New_York")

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
        t_vn_bar = times_idx[i].tz_convert("Asia/Ho_Chi_Minh").strftime("%H:%M")
        h, l, c = float(highs[i]), float(lows[i]), float(closes[i])
        atr = max(float(atrs[i]), 1e-4)
        atr_slow = max(float(atrs_slow[i]), 1e-4)
        vwap = float(vwaps[i])
        in_window = True if is_247 else (945 <= hm <= 1330)

        if active_order is not None:
            st = active_order["state"]
            if st == "PENDING":
                if i > active_order["expiry"] or (not is_247 and hm >= 1545):
                    active_order["state"] = "EXPIRED"
                    exp_reason = (
                        f"Tới 15:45 NY (trước giờ đóng cửa sàn CME) mà lệnh chờ chưa khớp tại {active_order['entry']:,.2f} -> Bot tự hủy lệnh chờ EOD."
                        if (not is_247 and hm >= 1545)
                        else f"Quá 50 phút (10 cây nến) giá không quay lại mép hộp {active_order['entry']:,.2f} -> Bot tự hủy lệnh chờ để không mua/bán đuổi."
                    )
                    timeline_events.append({
                        "time_vn": t_vn_bar,
                        "tag": "HỦY LỆNH CHỜ",
                        "color": "#94a3b8",
                        "text": exp_reason,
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
                            "tag": "CHỐT LỜI (+2.5R)",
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
                        active_order["closed_eod"] = True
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
                            "text": f"Giá tăng đạt mốc an toàn (+1.5R = {active_order['be_trig']:,.2f}) -> Bot tự động dời Cắt lỗ lên {active_order['sl']:,.2f} (có hiệu lực từ nến kế tiếp). Lệnh này từ giờ KHÔNG THỂ THUA!",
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
                            "tag": "CHỐT LỜI (+2.5R)",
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
                        active_order["closed_eod"] = True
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
                            "text": f"Giá giảm đạt mốc an toàn (+1.5R = {active_order['be_trig']:,.2f}) -> Bot tự dời Cắt lỗ xuống {active_order['sl']:,.2f} (có hiệu lực từ nến kế tiếp). Lệnh này KHÔNG THỂ THUA!",
                        })

        is_bar_closed = (not is_live_today) or (times_idx[i] + pd.Timedelta(minutes=5) <= now_ny)
        if active_order is None and in_window and is_bar_closed and not holiday_block and (atr >= 0.85 * atr_slow or is_247):
            fvg = detect_fvg_at(highs, lows, atrs, i, min_atr_ratio=0.10 if is_247 else 0.12)
            if fvg is not None:
                bull_m = bool(e200[i] >= e600[i] and e20[i] >= e60[i])
                bear_m = bool(e200[i] < e600[i] and e20[i] < e60[i])
                bull_ok = fvg.direction == "bullish" and bull_m and c > or_h and c > vwap
                bear_ok = fvg.direction == "bearish" and bear_m and c < or_l and c < vwap
                setup_tag = "Night Sniper OR15 + FVG"
                max_sl_pts = math.floor(((risk_budget - 2.20) / pt_val) / 0.25) * 0.25

                if bull_ok:
                    ent = _round_tick(float(fvg.high))
                    raw_sl = float(min(fvg.low, np.min(lows[max(0, i - 3) : i + 1])) - 0.15 * atr)
                    r_pts = ent - raw_sl
                    if 0.35 * atr <= r_pts <= 2.4 * atr:
                        sl = _round_tick(max(_round_tick(raw_sl), ent - max_sl_pts))
                        if sl >= ent:
                            sl = _round_tick(ent - 0.25)
                        sl_pts = ent - sl
                        tp = _round_tick(ent + 2.5 * sl_pts)
                        be_trig = _round_tick(ent + 1.5 * sl_pts)
                        micros = max(1, min(max_micros, int(risk_budget // (sl_pts * pt_val + 2.20))))
                        r_usd = round(micros * (sl_pts * pt_val + 2.20), 2)
                        tp_usd = round(micros * ((tp - ent) * pt_val - 2.20), 2)
                        sig_graft = bool(day_df["is_grafted"].iloc[i]) if "is_grafted" in day_df.columns else False
                        active_order = {
                            "state": "PENDING", "dir": "LONG", "setup": setup_tag, "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "signal_ts": str(times_idx[i]), "is_grafted": sig_graft,
                            "entry": ent, "sl": sl, "orig_sl": sl,
                            "tp": tp, "be_trig": be_trig,
                            "fvg_low": _round_tick(float(fvg.low)), "fvg_high": _round_tick(float(fvg.high)),
                            "micros": micros, "risk_usd": r_usd, "tp_usd": tp_usd, "r_pts": round(sl_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ MUA",
                            "color": "#facc15",
                            "text": f"[{setup_tag}] Tạo hộp trống FVG [{active_order['fvg_low']:,.2f} – {active_order['fvg_high']:,.2f}]. Bot đặt lệnh chờ MUA (BUY LIMIT) {micros} Micro tại {ent:,.2f} | Cắt lỗ khóa cứng: {sl:,.2f} (-${r_usd:.0f}) | Chốt lời: {tp:,.2f} (+${tp_usd:.0f}).",
                        })
                elif bear_ok:
                    ent = _round_tick(float(fvg.low))
                    raw_sl = float(max(fvg.high, np.max(highs[max(0, i - 3) : i + 1])) + 0.15 * atr)
                    r_pts = raw_sl - ent
                    if 0.35 * atr <= r_pts <= 2.4 * atr:
                        sl = _round_tick(min(_round_tick(raw_sl), ent + max_sl_pts))
                        if sl <= ent:
                            sl = _round_tick(ent + 0.25)
                        sl_pts = sl - ent
                        tp = _round_tick(ent - 2.5 * sl_pts)
                        be_trig = _round_tick(ent - 1.5 * sl_pts)
                        micros = max(1, min(max_micros, int(risk_budget // (sl_pts * pt_val + 2.20))))
                        r_usd = round(micros * (sl_pts * pt_val + 2.20), 2)
                        tp_usd = round(micros * ((ent - tp) * pt_val - 2.20), 2)
                        sig_graft = bool(day_df["is_grafted"].iloc[i]) if "is_grafted" in day_df.columns else False
                        active_order = {
                            "state": "PENDING", "dir": "SHORT", "setup": setup_tag, "signal_idx": i, "signal_time_vn": t_vn_bar,
                            "signal_ts": str(times_idx[i]), "is_grafted": sig_graft,
                            "entry": ent, "sl": sl, "orig_sl": sl,
                            "tp": tp, "be_trig": be_trig,
                            "fvg_low": _round_tick(float(fvg.low)), "fvg_high": _round_tick(float(fvg.high)),
                            "micros": micros, "risk_usd": r_usd, "tp_usd": tp_usd, "r_pts": round(sl_pts, 2),
                            "expiry": min(len(day_df) - 1, i + 10),
                            "floating_usd": 0.0, "realized_usd": 0.0,
                        }
                        timeline_events.append({
                            "time_vn": t_vn_bar,
                            "tag": "ĐẶT LỆNH CHỜ BÁN",
                            "color": "#facc15",
                            "text": f"[{setup_tag}] Tạo hộp trống FVG [{active_order['fvg_low']:,.2f} – {active_order['fvg_high']:,.2f}]. Bot đặt lệnh chờ BÁN (SELL LIMIT) {micros} Micro tại {ent:,.2f} | Cắt lỗ khóa cứng: {sl:,.2f} (-${r_usd:.0f}) | Chốt lời: {tp:,.2f} (+${tp_usd:.0f}).",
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
        t_vn = ts.tz_convert("Asia/Ho_Chi_Minh")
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
            "CLOSED_TP": f"Đã Chốt lời thành công (+2.5R = +${active_order['realized_usd']:.0f} USD) tại {active_order['tp']:,.2f}",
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
    expired_today: list[tuple[str, dict, str]] = []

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
            cache_day_k = (ticker, str(d_val), int(len(day_df)), float(day_df["close"].iloc[-1]), float(day_df["ema600"].iloc[-1]))
            if not is_today and cache_day_k in PAST_DAY_SCAN_CACHE:
                scanned = PAST_DAY_SCAN_CACHE[cache_day_k]
            else:
                scanned = _scan_day_session(day_df, d_val, ticker, pt_val, short_sym, sym_label, method_key=method_key, is_live_today=is_today)
                if not is_today and scanned["order"] is not None:
                    ord_p = scanned["order"]
                    if ord_p["state"] == "PENDING":
                        ord_p["state"] = "EXPIRED"
                    elif ord_p["state"] == "OPEN":
                        last_c = float(day_df["close"].iloc[-1])
                        last_t_vn = day_df.index[-1].tz_convert("Asia/Ho_Chi_Minh").strftime("%H:%M")
                        pts_eod = (last_c - ord_p["entry"]) if ord_p["dir"] == "LONG" else (ord_p["entry"] - last_c)
                        pnl_eod = round(pts_eod * pt_val * ord_p["micros"] - ord_p["micros"] * 2.20, 2)
                        ord_p["realized_usd"] = pnl_eod
                        ord_p["exit_time_vn"] = last_t_vn
                        ord_p["exit_ts"] = str(day_df.index[-1])
                        ord_p["closed_eod"] = True
                        ord_p["state"] = "CLOSED_TP" if pnl_eod > 25.0 else ("CLOSED_SL" if pnl_eod < -25.0 else "BREAKEVEN")
                        scanned["timeline"].append({
                            "time_vn": last_t_vn,
                            "tag": "ĐÓNG CUỐI PHIÊN (EOD)",
                            "color": "#38bdf8",
                            "text": f"Kết thúc phiên giao dịch tại {last_c:,.2f}, bot tự động tất toán lệnh trước giờ nghỉ ({pnl_eod:+.0f} USD).",
                        })
                if not is_today:
                    PAST_DAY_SCAN_CACHE[cache_day_k] = scanned
            results_by_sym[short_sym] = scanned
            if scanned["order"] is not None:
                ord_info = scanned["order"]
                if ord_info["state"] == "EXPIRED":
                    if is_today:
                        expired_today.append((short_sym, ord_info, str(d_val)))
                else:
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
        is_latest_day = any(c.get("is_latest_session") for c in day_cands)
        # On the live active session, prioritize earliest signal_ts (MNQ tiebreak) so a working PENDING Limit
        # order is never orphaned mid-session; on historical days, sort by fill_ts or signal_ts.
        day_cands.sort(
            key=lambda x: (
                pd.Timestamp(
                    (x["order"].get("signal_ts") if is_latest_day else (x["order"].get("fill_ts") or x["order"].get("signal_ts")))
                    or "2099-01-01 00:00:00-05:00"
                ),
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
            # No-Overlap: only allow second trade after first trade has exited
            ts1_exit = pd.Timestamp(t1_ord["exit_ts"]) if t1_ord.get("exit_ts") else pd.Timestamp("2099-01-01 00:00:00-05:00")
            t2_ref = t2_ord.get("fill_ts") or (t2_ord.get("signal_ts") if (is_latest_day and t2_ord.get("state") == "PENDING") else None)
            ts2_check = pd.Timestamp(t2_ref) if t2_ref else pd.Timestamp("1970-01-01 00:00:00-05:00")
            if t1_ord["state"] != "CLOSED_SL" and ts2_check > ts1_exit:
                all_journal_trades.append(t2)

    all_journal_trades.sort(
        key=lambda x: pd.Timestamp(x["order"].get("fill_ts") or x["order"].get("signal_ts") or f"{x['date']} 09:30:00-05:00"),
        reverse=True,
    )

    # Auto-Dispatch Live Orders for today's active session (after No-Overlap & 1-Loss Stop validation)
    now_ny_cur = pd.Timestamp.now(tz="America/New_York")
    for jt in all_journal_trades:
        if jt.get("is_latest_session"):
            o = jt["order"]
            st = o.get("state")
            if st == "PENDING":
                sig_ts_str = o.get("signal_ts")
                sig_age_sec = (now_ny_cur - pd.Timestamp(sig_ts_str)).total_seconds() if sig_ts_str else 0.0
                # Never fire a fresh PLACE_LIMIT on a stale signal > 15 min old (e.g. unblocked 50m later when first order expires)
                if sig_age_sec <= 900.0:
                    dispatch_live_order_action("PLACE_LIMIT", jt["sym"], o, jt["date"])
            elif st == "OPEN":
                if o.get("be_moved"):
                    dispatch_live_order_action("MOVE_SL_BREAKEVEN", jt["sym"], o, jt["date"])
            elif st in ("CLOSED_TP", "CLOSED_SL", "BREAKEVEN"):
                dispatch_live_order_action(f"ORDER_{st}", jt["sym"], o, jt["date"])

    # Dispatch ORDER_EXPIRED cancellation ONLY if a real PLACE_LIMIT was previously dispatched today
    for exp_sym, exp_ord, exp_date in expired_today:
        exp_sig_id = str(exp_ord.get("signal_ts") or f"{exp_ord.get('entry')}_{exp_ord.get('orig_sl', exp_ord.get('sl'))}")
        place_key = f"{exp_date}_{exp_sym}_PLACE_LIMIT_{exp_sig_id}"
        if place_key in DISPATCHED_EVENTS:
            dispatch_live_order_action("ORDER_EXPIRED", exp_sym, exp_ord, exp_date)

    today_ny_str = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
    return {
        "method_key": method_key,
        "method_info": METHODS_META[method_key],
        "pair_mode": pair_mode,
        "is_cloud_env": IS_CLOUD_ENV,
        "today_ny": today_ny_str,
        "today_red_news": fetch_today_red_news(today_ny_str),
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
<title>Topstep 50K Night Sniper v3.4 — MNQ + MES</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600;700&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #070b12;
    --surface: #0e1420;
    --surface-2: #121a29;
    --surface-3: #090d16;
    --border: rgba(148, 163, 184, 0.14);
    --border-strong: rgba(148, 163, 184, 0.25);
    --text: #f1f5f9;
    --text-soft: #cbd5e1;
    --muted: #94a3b8;
    --dim: #64748b;
    --green: #10b981;
    --green-soft: rgba(16, 185, 129, 0.12);
    --green-border: rgba(16, 185, 129, 0.28);
    --red: #f43f5e;
    --red-soft: rgba(244, 63, 94, 0.12);
    --blue: #38bdf8;
    --blue-soft: rgba(56, 189, 248, 0.12);
    --blue-border: rgba(56, 189, 248, 0.28);
    --gold: #f59e0b;
    --gold-soft: rgba(245, 158, 11, 0.12);
    --gold-border: rgba(245, 158, 11, 0.28);
    --purple: #a78bfa;
    --purple-soft: rgba(167, 139, 250, 0.12);
    --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
    --sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: var(--sans); }
  body {
    background: var(--bg);
    background-image:
      radial-gradient(ellipse 80% 45% at 50% -12%, rgba(56, 189, 248, 0.10), transparent),
      radial-gradient(ellipse 50% 35% at 95% 5%, rgba(16, 185, 129, 0.06), transparent);
    color: var(--text);
    padding: 16px 20px 32px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }
  .app-shell { max-width: 1580px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }

  /* Scrollbar */
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.22); border-radius: 99px; }
  ::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.38); }

  /* Header */
  .top-bar {
    background: linear-gradient(135deg, rgba(17, 25, 40, 0.96), rgba(12, 19, 33, 0.92));
    border: 1px solid var(--border);
    box-shadow: 0 8px 30px rgba(0, 0, 0, 0.35);
    padding: 14px 18px;
    border-radius: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .pulse-dot {
    width: 10px; height: 10px; border-radius: 50%;
    background: var(--green);
    box-shadow: 0 0 0 4px rgba(16, 185, 129, 0.18), 0 0 12px var(--green);
    animation: pulse 2s infinite;
    flex-shrink: 0;
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.55; transform: scale(1.18); }
  }
  .brand h1 { font-size: 16px; color: #fff; font-weight: 700; letter-spacing: -0.015em; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ver-chip {
    font-family: var(--mono); font-size: 11px; font-weight: 600;
    background: var(--blue-soft); color: var(--blue); border: 1px solid var(--blue-border);
    padding: 2px 8px; border-radius: 99px;
  }
  .brand-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .clock-pill {
    background: var(--surface-3);
    border: 1px solid var(--border-strong);
    padding: 8px 14px;
    border-radius: 10px;
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
    font-size: 12px;
    color: #e2e8f0;
    font-weight: 600;
    letter-spacing: -0.01em;
  }

  /* Locked Strategy Strip */
  .control-bar {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 16px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .ctrl-group { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ctrl-label { font-size: 11.5px; font-weight: 600; color: var(--muted); letter-spacing: 0.02em; text-transform: uppercase; margin-right: 4px; }
  .rule-chip {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 11px; border-radius: 99px;
    font-size: 12px; font-weight: 600;
  }
  .rule-chip.safe { background: var(--green-soft); color: #34d399; border: 1px solid var(--green-border); }
  .rule-chip.pair { background: var(--blue-soft); color: #7dd3fc; border: 1px solid var(--blue-border); }
  .rule-chip.news-alert { background: var(--red-soft); color: #fda4af; border: 1px solid rgba(244, 63, 94, 0.35); }
  .method-desc-bar {
    width: 100%;
    font-size: 12.5px;
    color: var(--text-soft);
    background: var(--surface-3);
    padding: 9px 13px;
    border-radius: 9px;
    border: 1px solid var(--border);
    border-left: 3px solid var(--blue);
  }

  /* Navigation Tabs */
  .nav-tabs { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; justify-content: space-between; }
  .tab-group {
    display: inline-flex; gap: 4px; flex-wrap: wrap;
    background: var(--surface);
    border: 1px solid var(--border);
    padding: 4px;
    border-radius: 11px;
  }
  .tab-btn {
    background: transparent;
    color: var(--muted);
    border: 1px solid transparent;
    padding: 8px 14px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 13px;
    font-weight: 600;
    transition: all 0.16s ease;
    display: inline-flex; align-items: center; gap: 6px;
  }
  .tab-btn:hover { color: var(--text); background: rgba(255, 255, 255, 0.04); }
  .tab-btn.active {
    background: linear-gradient(180deg, #0ea5e9, #0284c7);
    color: #fff;
    border-color: rgba(125, 211, 252, 0.45);
    box-shadow: 0 4px 14px rgba(2, 132, 199, 0.35);
  }
  .nav-actions { display: flex; gap: 8px; flex-wrap: wrap; }
  .btn-ghost {
    background: var(--surface);
    color: var(--text-soft);
    border: 1px solid var(--border-strong);
    padding: 8px 13px;
    border-radius: 9px;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 600;
    transition: all 0.15s ease;
  }
  .btn-ghost:hover { background: var(--surface-2); border-color: var(--blue-border); color: #fff; }
  .glossary-btn {
    background: var(--purple-soft);
    color: #ddd6fe;
    border: 1px solid rgba(167, 139, 250, 0.32);
    padding: 8px 13px;
    border-radius: 9px;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 600;
    transition: all 0.15s ease;
  }
  .glossary-btn:hover { background: rgba(167, 139, 250, 0.2); }

  /* Action Buttons (Tab 3 & Controls) */
  .btn-action {
    border: 1px solid transparent;
    padding: 8px 14px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 600;
    color: #fff;
    transition: all 0.15s ease;
    display: inline-flex; align-items: center; gap: 6px;
  }
  .btn-action:hover { filter: brightness(1.1); transform: translateY(-1px); }
  .btn-green { background: #059669; border-color: rgba(52, 211, 153, 0.4); }
  .btn-purple { background: #6d28d9; border-color: rgba(167, 139, 250, 0.4); }
  .btn-blue { background: #0284c7; border-color: rgba(56, 189, 248, 0.4); }
  .btn-amber { background: #b45309; border-color: rgba(245, 158, 11, 0.45); }
  .btn-teal { background: #0f766e; border-color: rgba(45, 212, 191, 0.4); }
  .btn-slate { background: #1e293b; border-color: var(--border-strong); color: var(--text-soft); }
  .btn-copy-xs {
    background: rgba(56, 189, 248, 0.14);
    color: #7dd3fc;
    border: 1px solid rgba(56, 189, 248, 0.3);
    padding: 2px 8px;
    border-radius: 5px;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
    margin-left: 6px;
  }
  .btn-copy-xs:hover { background: rgba(56, 189, 248, 0.25); color: #fff; }

  /* Glossary Drawer */
  .glossary-box {
    display: none;
    background: var(--surface);
    border: 1px solid rgba(167, 139, 250, 0.32);
    border-radius: 12px;
    padding: 14px;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 10px;
  }
  .g-item {
    background: var(--surface-3);
    padding: 11px 13px;
    border-radius: 9px;
    border: 1px solid var(--border);
    border-left: 3px solid var(--purple);
    font-size: 12.5px;
    color: var(--text-soft);
    line-height: 1.5;
  }
  .g-item b { color: #f8fafc; display: block; margin-bottom: 4px; font-size: 13px; }

  /* Account Summary Strip */
  .acct-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
  @media (max-width: 900px) { .acct-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 520px) { .acct-strip { grid-template-columns: 1fr; } }
  .acct-card {
    background: var(--surface);
    border: 1px solid var(--border);
    padding: 13px 16px;
    border-radius: 12px;
    position: relative;
    overflow: hidden;
  }
  .acct-card::before {
    content: ""; position: absolute; top: 0; left: 0; right: 0; height: 2px;
    background: linear-gradient(90deg, rgba(56, 189, 248, 0.55), rgba(16, 185, 129, 0.35), transparent);
  }
  .acct-card .lbl { font-size: 11.5px; font-weight: 600; color: var(--muted); }
  .acct-card .val {
    font-size: 19px; font-weight: 700; margin-top: 5px;
    font-family: var(--mono); font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
  }

  /* Panels & Charts */
  .dual-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  @media (max-width: 1120px) { .dual-grid { grid-template-columns: 1fr; } }
  .sym-panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
  }
  .sym-header {
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid var(--border);
    padding-bottom: 10px;
    flex-wrap: wrap; gap: 8px;
  }
  .sym-title { font-size: 14.5px; font-weight: 700; color: #f8fafc; letter-spacing: -0.01em; }
  .sym-price-badge {
    font-family: var(--mono); font-variant-numeric: tabular-nums;
    font-size: 12.5px; font-weight: 600; color: #e2e8f0;
    background: var(--surface-3);
    padding: 5px 11px; border-radius: 8px; border: 1px solid var(--border-strong);
  }
  canvas.sym-canvas {
    width: 100%; height: 350px; display: block;
    background: #090e18; border-radius: 10px; border: 1px solid var(--border);
  }

  .headline-banner {
    background: rgba(56, 189, 248, 0.07);
    border: 1px solid rgba(56, 189, 248, 0.22);
    border-left: 3px solid var(--blue);
    padding: 9px 13px;
    border-radius: 9px;
    font-size: 13px;
    font-weight: 600;
    color: #e0f2fe;
  }
  .steps-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
  @media (max-width: 600px) { .steps-grid { grid-template-columns: 1fr; } }
  .step-card {
    background: var(--surface-3);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
    font-size: 12.5px;
    color: var(--text-soft);
    line-height: 1.5;
  }
  .step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; font-weight: 700; font-size: 11.5px; color: var(--blue); gap: 6px; }
  .pill-ok {
    background: var(--green-soft); color: #34d399; border: 1px solid var(--green-border);
    padding: 2px 8px; border-radius: 99px; font-size: 11px; font-weight: 600; white-space: nowrap;
  }
  .pill-wait {
    background: var(--gold-soft); color: #fbbf24; border: 1px solid var(--gold-border);
    padding: 2px 8px; border-radius: 99px; font-size: 11px; font-weight: 600; white-space: nowrap;
  }

  .timeline-box {
    background: var(--surface-3);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 11px 13px;
    display: flex;
    flex-direction: column;
    gap: 7px;
    font-size: 12.5px;
    color: var(--text-soft);
  }
  .tl-row { display: flex; gap: 9px; align-items: flex-start; line-height: 1.45; }
  .tl-tag {
    font-family: var(--mono); font-size: 10.5px; font-weight: 700;
    padding: 2px 7px; border-radius: 5px; white-space: nowrap; color: #050811;
    margin-top: 1px;
  }

  /* Tab 2 Journal */
  .journal-layout { display: none; grid-template-columns: 420px minmax(0, 1fr); gap: 14px; }
  @media (max-width: 1020px) { .journal-layout { grid-template-columns: 1fr; } }
  .j-list-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 14px;
    max-height: 760px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .j-item {
    background: var(--surface-3);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 11px 13px;
    cursor: pointer;
    transition: all 0.14s ease;
  }
  .j-item:hover { border-color: var(--border-strong); background: var(--surface-2); }
  .j-item.active { border-color: var(--blue); background: rgba(56, 189, 248, 0.08); box-shadow: inset 3px 0 0 var(--blue); }
  .j-detail-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
  }
  canvas.detail-canvas {
    width: 100%; height: 390px; display: block;
    background: #090e18; border-radius: 10px; border: 1px solid var(--border);
  }
  .detail-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 9px; }
  .dm-box {
    background: var(--surface-3);
    padding: 10px 12px;
    border-radius: 9px;
    border: 1px solid var(--border);
    font-size: 11.5px;
    color: var(--muted);
  }
  .dm-box b { display: block; font-size: 14.5px; margin-top: 3px; font-family: var(--mono); font-variant-numeric: tabular-nums; }

  /* Tab 3 Auto Execution */
  .auto-layout { display: none; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  @media (max-width: 1020px) { .auto-layout { grid-template-columns: 1fr; } }
  .form-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  @media (max-width: 600px) { .form-grid-2 { grid-template-columns: 1fr; } }
  .form-lbl { display: block; font-size: 11.5px; font-weight: 600; color: var(--muted); margin-bottom: 5px; }
  .form-input, .form-select {
    width: 100%;
    background: var(--surface-3);
    color: var(--text);
    border: 1px solid var(--border-strong);
    padding: 9px 11px;
    border-radius: 8px;
    font-size: 13px;
    outline: none;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .form-input:focus, .form-select:focus {
    border-color: var(--blue);
    box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.15);
  }
  .callout-box {
    font-size: 12.5px; color: var(--text-soft); line-height: 1.55;
    background: var(--surface-3); padding: 11px 13px; border-radius: 10px;
    border: 1px solid var(--border);
  }
  .callout-box.green { border-left: 3px solid var(--green); }
  .callout-box.red { border-left: 3px solid var(--red); }
  .ticket-box {
    background: var(--surface-3);
    border: 1px solid var(--border-strong);
    border-radius: 10px;
    padding: 12px 14px;
    font-family: var(--mono);
    font-size: 12.5px;
    color: #fde68a;
    line-height: 1.65;
  }
  @media (max-width: 640px) {
    body { padding: 10px; }
    canvas.sym-canvas { height: 290px; }
    canvas.detail-canvas { height: 310px; }
  }
</style>
</head>
<body>
<div class="app-shell">

  <div class="top-bar">
    <div class="brand">
      <div class="pulse-dot"></div>
      <div>
        <h1>Topstep 50K Night Sniper <span class="ver-chip">v3.4 • MNQ + MES</span></h1>
        <div class="brand-sub">Quét nến 5m từng giây (:01.5s) • Làm tròn chuẩn Tick 0.25 CME • Khóa SL -$200 • Đóng hết trước 03:45 VN</div>
      </div>
    </div>
    <div class="clock-pill" id="liveWallClock">Đang đồng bộ đồng hồ sàn CME...</div>
  </div>

  <!-- LOCKED GOLD-STANDARD CONFIGURATION BANNER -->
  <div class="control-bar">
    <div class="ctrl-group">
      <span class="ctrl-label">Cấu hình thi quỹ đã khóa</span>
      <input type="hidden" id="methodSelect" value="V34_SAFE">
      <input type="hidden" id="pairSelect" value="MNQ_MES">
      <span class="rule-chip safe">Night Sniper v3.4 Safe • SL Tối đa -$200 • Trần 6 Micro • No-Overlap • 1-Loss Stop</span>
      <span class="rule-chip pair">Cặp chiến lược: MNQ (NAS100) + MES (US500)</span>
      <span class="rule-chip safe" id="redNewsBadge">Lịch Tin Đỏ USD: Đang kiểm tra...</span>
    </div>
    <div class="method-desc-bar" id="methodDescText">
      <b>Quy tắc thực chiến:</b> Quét song song <b>MNQ (NAS100)</b> và <b>MES (US500)</b> trong khung <b>21:45 – 01:30 VN</b> (09:45 – 13:30 NY, né FOMC 14:00 NY), tại 1 thời điểm chỉ vào tối đa 1 lệnh (No-Overlap — ưu tiên MNQ), SL tối đa -$200/lệnh, kéo Hòa vốn ở +1.5R, chốt lời +2.5R, thua 1 lệnh nghỉ hết đêm.
    </div>
  </div>

  <!-- Navigation Tabs & Beginner Glossary Toggle -->
  <div class="nav-tabs">
    <div class="tab-group">
      <button class="tab-btn active" id="tabBtnLive" onclick="switchTab('LIVE')">Biểu Đồ Live (MNQ + MES)</button>
      <button class="tab-btn" id="tabBtnJournal" onclick="switchTab('JOURNAL')">Nhật Ký Lệnh (<span id="journalCountBadge">0</span>)</button>
      <button class="tab-btn" id="tabBtnAuto" onclick="switchTab('AUTO')">Tự Động &amp; Telegram</button>
    </div>
    <div class="nav-actions">
      <button class="glossary-btn" onclick="toggleGlossary()">Giải thích thuật ngữ (30s)</button>
      <button class="btn-ghost" onclick="refreshAll()">Cập nhật ngay</button>
    </div>
  </div>

  <!-- Beginner Glossary Drawer -->
  <div class="glossary-box" id="glossaryDrawer">
    <div class="g-item">
      <b>1. Cặp MNQ (NAS100) &amp; MES (US500) là gì?</b>
      • <b>MNQ (NAS100)</b>: 100 công ty công nghệ Mỹ ($2/điểm/Micro).<br>
      • <b>MES (US500)</b>: 500 công ty lớn nhất Mỹ ($5/điểm/Micro).<br>
      • Quét song song 2 mã nhưng <b>tại 1 thời điểm chỉ giữ tối đa 1 lệnh</b>.
    </div>
    <div class="g-item">
      <b>2. Vùng mở cửa OR15 (21:30 – 21:45 VN) là gì?</b>
      Đỉnh cao nhất (vạch xanh) và Đáy thấp nhất (vạch đỏ) trong 15 phút đầu phiên Mỹ. Giá nằm kẹt bên trong là vùng nhiễu -> <b>Ngồi im không đánh!</b>
    </div>
    <div class="g-item">
      <b>3. Đường VWAP (Tím) &amp; EMA là gì?</b>
      Mức giá trung bình theo khối lượng của quỹ lớn trong ngày. Giá <b>trên VWAP + EMA dốc lên</b> -> Phe Mua làm chủ -> Chỉ canh Long.
    </div>
    <div class="g-item">
      <b>4. Hộp vàng FVG &amp; Lệnh chờ Limit là gì?</b>
      Khoảng trống mất cân bằng khi giá bứt tốc. Bot không mua đuổi mà đặt sẵn lệnh chờ (<b>Limit</b>) ở mép hộp vàng đợi giá hồi về đón.
    </div>
    <div class="g-item">
      <b>5. Khóa SL -$200, Khiên Hòa Vốn (+1.5R) &amp; TP (+2.5R)</b>
      Mỗi lệnh khóa cứng rủi ro tối đa <b>-$200 (-1R)</b>. Giá chạy đạt <b>+1.5R</b>, bot kéo SL về điểm vào -> Lệnh từ đó bất tử!
    </div>
  </div>

  <!-- Top Account Summary Strip (Campaign Performance from 2026-10-08 under Topstep 50K Rules) -->
  <div class="acct-strip">
    <div class="acct-card"><div class="lbl">Số Dư Topstep 50K (Từ 08/10)</div><div class="val" id="stBal" style="color:var(--green);">$50,000</div></div>
    <div class="acct-card"><div class="lbl">Lãi Ròng / Mục Tiêu +$3,000</div><div class="val" id="stProg">$0 / $3,000</div></div>
    <div class="acct-card"><div class="lbl">Đệm An Toàn EOD MLL (Khóa $50K)</div><div class="val" id="stDd" style="color:var(--blue);">$2,000 còn lại</div></div>
    <div class="acct-card"><div class="lbl">Tổng Kết Lệnh (Từ 08/10)</div><div class="val" id="stWL">0 Thắng - 0 Hòa - 0 Thua</div></div>
  </div>

  <!-- ==================== TAB 1: SIDE-BY-SIDE LIVE CHARTS ==================== -->
  <div class="dual-grid" id="liveTabView">
    <!-- LEFT CHART -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" id="leftTitle">MNQ (NAS100)</span>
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
        <span class="sym-title" id="rightTitle">MES (US500)</span>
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
      <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border); padding-bottom:10px; gap:8px;">
        <h3 style="font-size:14px; font-weight:700; color:#f8fafc;">Nhật Ký Lệnh (Từ 08/10)</h3>
        <select id="journalFilterSym" class="form-select" onchange="updateStatsAndJournal()" style="width:auto; padding:5px 10px; font-size:12px;">
          <option value="TOPSTEP">MNQ + MES (Topstep)</option>
          <option value="MNQ">Chỉ MNQ (NAS100)</option>
          <option value="MES">Chỉ MES (US500)</option>
        </select>
      </div>
      <div style="font-size:12px; color:var(--muted);">Chọn 1 lệnh bên dưới để xem biểu đồ nến &amp; diễn biến từng phút bên phải:</div>
      <div id="journalItemsContainer" style="display:flex; flex-direction:column; gap:8px;"></div>
    </div>

    <div class="j-detail-card">
      <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border); padding-bottom:10px; flex-wrap:wrap; gap:8px;">
        <h3 id="detailTitle" style="font-size:15px; font-weight:700; color:#f8fafc;">Chi Tiết Lệnh: Chọn 1 lệnh bên trái</h3>
        <span id="detailStateBadge" class="pill-ok">--</span>
      </div>
      <div class="detail-metrics" id="detailMetricsGrid"></div>
      <canvas class="detail-canvas" id="detailCanvas" width="820" height="390"></canvas>
      <div class="timeline-box" id="detailTimelineBox"></div>
    </div>
  </div>

  <!-- ==================== TAB 3: TOPSTEPX EXECUTION & COMPLIANCE CENTER ==================== -->
  <div class="auto-layout" id="autoTabView" style="display:none;">
    <!-- PANEL 1: SAFE TELEGRAM + 1-CLICK COPY TICKET (100% COMPLIANT FOR COMBINE, XFA & LIVE FUNDED) -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" style="color:#34d399;">Telegram Báo Kèo + Phiếu Lệnh 0.25 Tick ($0 Phí)</span>
        <span class="pill-ok" id="autoModeBadge">KHUYÊN DÙNG 100%</span>
      </div>
      <div class="callout-box green">
        <b>Tại sao cách này an toàn tuyệt đối cho gói $49?</b><br>
        • Hợp lệ 100% trên cả <b>Combine, Express Funded (XFA) và Live Funded (LFA)</b>.<br>
        • <b>$0 tốn phí API ProjectX</b> (~$29/tháng) và <b>0% rủi ro bot click nhầm mất SL</b>.<br>
        • Khi đóng nến <code>:01.5s</code> có kèo chuẩn, Cloud gửi thẳng phiếu lệnh vào <b>Telegram</b> (đã làm tròn chuẩn <code>0.25 tick</code> CME) để bạn nhập nhanh trong 5 giây.
      </div>

      <div class="form-grid-2">
        <div>
          <label class="form-lbl">Telegram Bot Token (Từ @BotFather)</label>
          <input id="cfgTgToken" class="form-input" type="password" placeholder="VD: 7123456:AAH...">
        </div>
        <div>
          <label class="form-lbl">Telegram Chat ID (Từ @userinfobot)</label>
          <input id="cfgTgChat" class="form-input" type="text" placeholder="VD: 123456789">
        </div>
      </div>

      <div id="liveTicketCopyBox" class="ticket-box">
        Chưa có lệnh đang chờ (PENDING) trong phiên hôm nay. Khi xuất hiện hộp FVG, phiếu copy Limit / SL / TP / Micro sẽ hiện tại đây.
      </div>

      <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
        <button class="btn-action btn-green" onclick="saveAutoConfig()">Lưu Cấu Hình</button>
        <button class="btn-action btn-purple" onclick="detectTelegramChat()">Tự Dò Chat ID</button>
        <button class="btn-action btn-blue" onclick="testFireOrder()">Bắn Thử Telegram</button>
        <button class="btn-action btn-amber" id="btnPauseTonight" onclick="togglePauseTonight()">Tạm Nghỉ Đêm Nay</button>
        <button class="btn-action btn-slate" onclick="triggerSelfUpdate()">Kéo Code Mới Từ GitHub</button>
      </div>
      <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
        <span id="pauseStatusBadge" class="pill-ok">Sẵn sàng bắn kèo</span>
        <span id="cfgSaveMsg" style="font-size:12.5px; color:#34d399; font-weight:600;"></span>
      </div>

      <div class="timeline-box">
        <div style="font-size:12px; font-weight:700; color:var(--text);">Nhật Ký Tín Hiệu &amp; Bắn Lệnh (Execution Logs)</div>
        <div id="execLogsBox" style="font-size:12px; color:var(--muted); display:flex; flex-direction:column; gap:6px;">Chưa có tín hiệu bắn mới trong phiên này.</div>
      </div>
    </div>

    <!-- PANEL 2: OFFICIAL PROJECTX GATEWAY API (LOCAL MAC HOME IP ONLY) -->
    <div class="sym-panel">
      <div class="sym-header">
        <span class="sym-title" style="color:#fbbf24;">Tùy Chọn Auto-API ProjectX (Chỉ IP Nhà Riêng)</span>
        <span class="pill-wait" id="cloudIpGuardBadge">Đang kiểm tra IP...</span>
      </div>
      <div class="callout-box red">
        <b>Quy định &amp; Cài đặt BẮT BUỘC của TopstepX:</b><br>
        1. Topstep <b>CẤM bắn lệnh từ Cloud/VPS</b> -> Hệ thống đã <b>tự khóa chặn</b> không cho Render Cloud tự gửi lệnh API.<br>
        2. Chạy Auto-API hoàn toàn phải bật trên <b>Chromebook / Mac ở nhà (<code>http://localhost:8765</code>)</b> và có gói <b>ProjectX API Access</b> (Combine &amp; XFA).<br>
        3. <b style="color:#fbbf24;">QUAN TRỌNG (Auto OCO Brackets):</b> Vào TopstepX &rarr; <b>Settings &rarr; Risk Settings</b> &rarr; bấm <b>"Switch to Auto OCO Brackets"</b> (nếu để <i>Position Brackets</i> sàn báo <code>errorCode 2</code>).
      </div>

      <div class="form-grid-2">
        <div>
          <label class="form-lbl">Chế độ Bắn Lệnh</label>
          <select id="cfgMode" class="form-select">
            <option value="TELEGRAM_MANUAL">Khuyên dùng: Báo Telegram + Nhập tay 5s ($0 phí)</option>
            <option value="LOCAL_PROJECTX_API">Auto ProjectX API Chính Chủ (Máy nhà)</option>
          </select>
        </div>
        <div>
          <label class="form-lbl">Numeric Account ID TopstepX</label>
          <input id="cfgAccountId" class="form-input" type="text" placeholder="VD: 1234567 (Số ID tài khoản)">
        </div>
        <div>
          <label class="form-lbl">TopstepX / ProjectX Username</label>
          <input id="cfgUser" class="form-input" type="text" placeholder="Username đăng nhập TopstepX">
        </div>
        <div>
          <label class="form-lbl">ProjectX API Key (Settings &rarr; API)</label>
          <input id="cfgApiKey" class="form-input" type="password" placeholder="Dán API Key ProjectX...">
        </div>
      </div>

      <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
        <button class="btn-action btn-teal" onclick="checkProjectXAccounts()">Tự Lấy Account ID TopstepX</button>
        <span id="pxAccountsBox" style="font-size:12px; color:var(--muted);">Nhập Username + API Key trên máy nhà để tự điền Account ID.</span>
      </div>

      <div class="callout-box">
        <b style="color:var(--blue);">Checklist 5 Luật Vàng Topstep 50K Đã Khóa Sẵn Trong Bot:</b><br>
        • <b>Tài khoản 50K:</b> Mục tiêu <b>+$3,000</b> | Max Loss Limit EOD: <b>-$2,000</b> (khóa ở $50,000 khi đóng ngày đạt $52,000).<br>
        • <b>Luật Consistency 55%:</b> 1 ngày không vượt <b>+$1,650</b> (Lệnh thắng chuẩn ~+$500 -> cực kỳ an toàn).<br>
        • <b>Đóng hết trước giờ sàn (15:10 CT / 04:10 VN):</b> Bot tự cắt EOD lúc <b>03:45 VN (15:45 NY)</b> sớm 25 phút.<br>
        • <b>Luật Tin Đỏ:</b> Tránh bấm lệnh mới quanh tin <b>FOMC, NFP, CPI, PPI</b>.<br>
        • <b>Render Cloud Free:</b> Muốn giữ cấu hình vĩnh viễn trên Cloud hãy đặt <code>TELEGRAM_BOT_TOKEN</code> &amp; <code>TELEGRAM_CHAT_ID</code> trong Environment Variables trên Render.
      </div>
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
}

function copyVal(txt, label) {
  navigator.clipboard.writeText(String(txt));
  const msg = document.getElementById('cfgSaveMsg');
  if (msg) msg.textContent = `📋 Đã copy ${label}: ${txt}`;
}

let _cfgLoadedOnce = false;
let _latestTodayNy = '';
function renderAutoExecPanel(cfg, logs, isCloudEnv, leftSnap, rightSnap, todayNy) {
  if (todayNy) _latestTodayNy = todayNy;
  const effTodayNy = todayNy || _latestTodayNy;
  const ipBadge = document.getElementById('cloudIpGuardBadge');
  if (ipBadge) {
    ipBadge.textContent = isCloudEnv ? '🔒 ĐANG Ở CLOUD: CHỈ BÁO TELEGRAM (CHẶN BẮN API)' : '🏠 ĐANG Ở MÁY NHÀ (HỢP LỆ CHẠY API)';
    ipBadge.className = isCloudEnv ? 'pill-wait' : 'pill-ok';
  }
  const pauseBadge = document.getElementById('pauseStatusBadge');
  const pauseBtn = document.getElementById('btnPauseTonight');
  const isPausedToday = Boolean(cfg && cfg.paused_date && effTodayNy && cfg.paused_date === effTodayNy);
  if (pauseBadge && pauseBtn) {
    if (isPausedToday) {
      pauseBadge.textContent = `⏸️ ĐANG KHÓA ĐÊM NAY (${cfg.paused_date}) — NÉ TIN BÃO`;
      pauseBadge.className = 'pill-wait';
      pauseBtn.textContent = '▶️ Mở Lại Giao Dịch Đêm Nay';
      pauseBtn.style.background = '#059669';
    } else {
      pauseBadge.textContent = '🟢 Sẵn sàng bắn kèo (Không tạm khóa)';
      pauseBadge.className = 'pill-ok';
      pauseBtn.textContent = '⏸️ Tạm Nghỉ Đêm Nay (Né Tin Bão)';
      pauseBtn.style.background = '#b45309';
    }
  }
  const activeSnap = [leftSnap, rightSnap].find(s => s && s.order && (s.order.state === 'PENDING' || s.order.state === 'OPEN'));
  const tBox = document.getElementById('liveTicketCopyBox');
  if (tBox) {
    if (activeSnap) {
      const o = activeSnap.order;
      tBox.innerHTML = `<b>KÈO LIVE: ${activeSnap.short_sym} ${o.dir} ${o.micros} Micro (${o.state})</b><br>
        • Limit Entry: <b>${o.entry}</b> <button class="btn-copy-xs" onclick="copyVal('${o.entry}','Entry')">Copy</button><br>
        • Stop Loss (-$${o.risk_usd.toFixed(0)}): <b>${o.sl}</b> <button class="btn-copy-xs" onclick="copyVal('${o.sl}','SL')">Copy</button><br>
        • Take Profit (+$${(o.tp_usd||o.risk_usd*2).toFixed(0)}): <b>${o.tp}</b> <button class="btn-copy-xs" onclick="copyVal('${o.tp}','TP')">Copy</button>`;
    } else {
      tBox.innerHTML = `🟢 Hiện tại phiên hôm nay chưa có lệnh đang treo. Khi có hộp FVG đóng nến lúc :01.5s, phiếu copy chuẩn 0.25 tick sẽ bật sáng tại đây!`;
    }
  }
  if (cfg && !_cfgLoadedOnce) {
    _cfgLoadedOnce = true;
    document.getElementById('cfgMode').value = cfg.mode || 'TELEGRAM_MANUAL';
    document.getElementById('cfgAccountId').value = cfg.account_id || '';
    document.getElementById('cfgUser').value = cfg.projectx_user || '';
    document.getElementById('cfgApiKey').value = cfg.projectx_api_key || '';
    document.getElementById('cfgTgToken').value = cfg.telegram_bot_token || '';
    document.getElementById('cfgTgChat').value = cfg.telegram_chat_id || '';
  }
  if (cfg) {
    const modeMap = {
      'TELEGRAM_MANUAL': '🛡️ TELEGRAM + NHẬP TAY 5s ($0 PHÍ)',
      'LOCAL_PROJECTX_API': isCloudEnv ? '🔒 ĐÃ CHẶN API TRÊN CLOUD' : '⚡ AUTO PROJECTX API (MÁY MAC)'
    };
    document.getElementById('autoModeBadge').textContent = modeMap[cfg.mode] || cfg.mode;
  }
  const box = document.getElementById('execLogsBox');
  if (logs && logs.length) {
    box.innerHTML = logs.map(l => `
      <div class="tl-row" style="border-bottom:1px solid #1e293b; padding-bottom:4px;">
        <span class="tl-tag" style="background:#22c55e">${l.time_vn} • ${l.action}</span>
        <span style="color:#f8fafc;"><b>${l.summary}</b> <span style="color:#38bdf8;">[ProjectX API: ${l.results.projectx_api} | Telegram: ${l.results.telegram}]</span></span>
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
    telegram_bot_token: document.getElementById('cfgTgToken').value,
    telegram_chat_id: document.getElementById('cfgTgChat').value,
  };
  const r = await fetch('/api/auto_exec_config', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
  const d = await r.json();
  _cfgLoadedOnce = false;
  renderAutoExecPanel(d.config, d.logs, d.is_cloud_env, null, null);
  document.getElementById('cfgSaveMsg').textContent = '✅ Đã lưu cấu hình!';
}

async function testFireOrder() {
  document.getElementById('cfgSaveMsg').textContent = '⏳ Đang test đường truyền...';
  const r = await fetch('/api/test_fire_order', {method:'POST'});
  const d = await r.json();
  renderAutoExecPanel(d.config, d.logs, d.is_cloud_env, null, null);
  document.getElementById('cfgSaveMsg').textContent = '🚀 Đã bắn lệnh nháp xong! Kiểm tra Nhật ký & Telegram.';
}

async function detectTelegramChat() {
  document.getElementById('cfgSaveMsg').textContent = '🔍 Đang quét tin nhắn từ @topsteptrade_bot...';
  const r = await fetch('/api/detect_telegram_chat', {method:'POST'});
  const d = await r.json();
  _cfgLoadedOnce = false;
  renderAutoExecPanel(d.config, d.logs, d.is_cloud_env, null, null, _latestTodayNy);
  document.getElementById('cfgSaveMsg').textContent = d.chat_id ? `✅ Đã bắt được Chat ID: ${d.chat_id}` : '⚠️ Chưa thấy tin nhắn — hãy mở @topsteptrade_bot bấm START rồi thử lại!';
}

async function togglePauseTonight() {
  const r = await fetch('/api/toggle_pause_today', {method:'POST'});
  const d = await r.json();
  renderAutoExecPanel(d.config, d.logs, d.is_cloud_env, null, null, d.today_ny);
  document.getElementById('cfgSaveMsg').textContent = d.paused_today
    ? `⏸️ Đã KHÓA giao dịch đêm ${d.today_ny} để né tin bão!`
    : `▶️ Đã MỞ LẠI giao dịch bình thường cho đêm ${d.today_ny}!`;
}

async function checkProjectXAccounts() {
  const box = document.getElementById('pxAccountsBox');
  box.textContent = '⏳ Đang hỏi danh sách tài khoản TopstepX...';
  const r = await fetch('/api/projectx_accounts', {method:'POST'});
  const d = await r.json();
  if (d.ok && d.accounts && d.accounts.length) {
    box.innerHTML = d.accounts.map(a => {
      const okTrade = a.canTrade !== false;
      const st = okTrade ? '🟢 Active' : '🔒 Locked';
      const col = okTrade ? '#4ade80' : '#f87171';
      return `<span style="color:${col};">• ID: <b>${a.id}</b> | ${a.name || 'Account'} | Bal: $${Number(a.balance || 0).toLocaleString()} (${st})</span>`;
    }).join(' &nbsp;|&nbsp; ');
    const tradable = d.accounts.filter(a => a.canTrade !== false);
    if (tradable.length === 1) {
      _cfgLoadedOnce = false;
      renderAutoExecPanel(d.config, d.logs, d.is_cloud_env, null, null, _latestTodayNy);
    }
  } else {
    box.innerHTML = `<span style="color:#f87171;">⚠️ ${d.error || 'Không lấy được tài khoản'}</span>`;
  }
}

async function triggerSelfUpdate() {
  document.getElementById('cfgSaveMsg').textContent = '🔄 Đang kiểm tra bản cập nhật trên GitHub...';
  const r = await fetch('/api/self_update', {method:'POST'});
  const d = await r.json();
  if (d.status === 'UPDATED_RESTARTING') {
    document.getElementById('cfgSaveMsg').textContent = `✅ Đã kéo bản ${d.sha} (${d.commit || ''})! Trạm tự khởi động lại sau 5s...`;
  } else if (d.status === 'UP_TO_DATE') {
    document.getElementById('cfgSaveMsg').textContent = `✅ Đang chạy bản mới nhất (${d.sha})!`;
  } else {
    document.getElementById('cfgSaveMsg').textContent = `ℹ️ Trạng thái cập nhật: ${d.status} ${d.error || ''}`;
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
  document.getElementById(prefix + 'Title').textContent = `${snap.sym_label}`;
  document.getElementById(prefix + 'PriceBadge').textContent = `${snap.price.toLocaleString('en-US', {minimumFractionDigits:2})}  •  VWAP ${snap.vwap.toLocaleString('en-US', {minimumFractionDigits:1})}`;
  document.getElementById(prefix + 'Headline').textContent = `${snap.summary_headline}`;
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
  let runningBal = 50000, peakEod = 50000;
  [...filtered].reverse().forEach(({item}) => {
    const o = item.order;
    if (o.state === 'CLOSED_TP') { w++; runningBal += (o.realized_usd || 0); }
    else if (o.state === 'BREAKEVEN') { be++; runningBal += (o.realized_usd || 0); }
    else if (o.state === 'CLOSED_SL') { l++; runningBal += (o.realized_usd || 0); }
    else if (o.state === 'OPEN') { openCnt++; runningBal += (o.floating_usd || 0); }
    if (runningBal > peakEod) peakEod = runningBal;
  });
  netSum = runningBal - 50000;
  const mllFloor = Math.min(50000, peakEod - 2000);
  const curBal = runningBal;
  const ddRem = Math.max(0, curBal - mllFloor);
  document.getElementById('stBal').textContent = `$${curBal.toLocaleString('en-US', {maximumFractionDigits:0})}`;
  document.getElementById('stBal').style.color = netSum >= 0 ? '#4ade80' : '#f87171';
  document.getElementById('stProg').textContent = `${netSum>=0?'+':''}$${netSum.toFixed(0)} / $3,000`;
  document.getElementById('stDd').textContent = `$${ddRem.toFixed(0)} (MLL $${mllFloor.toLocaleString('en-US', {maximumFractionDigits:0})})`;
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
    if (o.state === 'CLOSED_TP') { badgeColor = '#4ade80'; statusTxt = `${o.closed_eod ? 'THẮNG EOD' : 'THẮNG +2.5R'} (+$${o.realized_usd.toFixed(0)})`; }
    else if (o.state === 'BREAKEVEN') { badgeColor = '#fde047'; statusTxt = `HÒA VỐN (+$${o.realized_usd.toFixed(0)})`; }
    else if (o.state === 'CLOSED_SL') { badgeColor = '#f87171'; statusTxt = `${o.closed_eod ? 'ĐÓNG EOD' : 'CẮT LỖ -1R'} (${o.realized_usd.toFixed(0)}$)`; }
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
    <div class="dm-box"><span>Mốc Kéo Hòa Vốn (+1.5R)</span><b style="color:#facc15">${o.be_trig}</b></div>
    <div class="dm-box"><span>Đích Chốt Lời (+2.5R)</span><b style="color:#4ade80">${o.tp} (+$${tpExpected.toFixed(0)})</b></div>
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
  ctx.fillStyle = '#090e18';
  ctx.fillRect(0, 0, W, H);

  let minP = Infinity, maxP = -Infinity;
  visibleBars.forEach(b => {
    minP = Math.min(minP, b.low);
    maxP = Math.max(maxP, b.high);
    if (b.order) { minP = Math.min(minP, b.order.sl, b.order.tp); maxP = Math.max(maxP, b.order.sl, b.order.tp); }
  });
  minP = Math.min(minP, orLow); maxP = Math.max(maxP, orHigh);
  const pad = (maxP - minP) * 0.14 || 10;
  minP -= pad; maxP += pad;
  const plotW = W - 74;
  const yOf = p => H - 26 - ((p - minP) / (maxP - minP)) * (H - 46);
  const stepX = (W - 92) / Math.max(visibleBars.length + 2, 18);

  // Subtle TradingView-style price grid & right axis
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.08)';
  ctx.lineWidth = 1;
  for (let g = 0; g < 5; g++) {
    const py = 18 + g * ((H - 46) / 4);
    const price = maxP - (g / 4) * (maxP - minP);
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(plotW, py); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.font = '10.5px "JetBrains Mono", monospace';
    ctx.fillText(price.toFixed(1), plotW + 6, py + 4);
  }
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
  ctx.beginPath(); ctx.moveTo(plotW, 0); ctx.lineTo(plotW, H - 20); ctx.stroke();

  // OR15 Corridor
  const yOrH = yOf(orHigh), yOrL = yOf(orLow);
  ctx.fillStyle = 'rgba(56, 189, 248, 0.045)';
  ctx.fillRect(0, yOrH, plotW, yOrL - yOrH);
  ctx.strokeStyle = 'rgba(16, 185, 129, 0.75)'; ctx.setLineDash([4, 4]); ctx.lineWidth = 1.25;
  ctx.beginPath(); ctx.moveTo(0, yOrH); ctx.lineTo(plotW, yOrH); ctx.stroke();
  ctx.fillStyle = '#34d399'; ctx.font = '600 10px Inter, sans-serif';
  ctx.fillText(`OR15 High (${orHigh})`, 8, yOrH - 5);

  ctx.strokeStyle = 'rgba(244, 63, 94, 0.75)';
  ctx.beginPath(); ctx.moveTo(0, yOrL); ctx.lineTo(plotW, yOrL); ctx.stroke();
  ctx.fillStyle = '#fb7185';
  ctx.fillText(`OR15 Low (${orLow})`, 8, yOrL + 13);
  ctx.setLineDash([]);

  // Active Order Box
  const lastB = visibleBars[visibleBars.length - 1];
  if (lastB.order) {
    const ord = lastB.order;
    const xStart = Math.max(0, (ord.signal_idx - 2)) * stepX + 14;
    const xEnd = Math.min(plotW, visibleBars.length * stepX + 20);
    const yFvgH = yOf(ord.fvg_high), yFvgL = yOf(ord.fvg_low);
    ctx.fillStyle = 'rgba(245, 158, 11, 0.16)';
    ctx.strokeStyle = 'rgba(245, 158, 11, 0.7)';
    ctx.fillRect(xStart, yFvgH, xEnd - xStart, Math.max(4, yFvgL - yFvgH));
    ctx.strokeRect(xStart, yFvgH, xEnd - xStart, Math.max(4, yFvgL - yFvgH));

    const yEnt = yOf(ord.entry), ySl = yOf(ord.sl), yTp = yOf(ord.tp), yBe = yOf(ord.be_trig);
    ctx.fillStyle = 'rgba(16, 185, 129, 0.10)';
    ctx.fillRect(xStart, Math.min(yEnt, yTp), xEnd - xStart, Math.abs(yTp - yEnt));
    ctx.fillStyle = 'rgba(244, 63, 94, 0.11)';
    ctx.fillRect(xStart, Math.min(yEnt, ySl), xEnd - xStart, Math.abs(ySl - yEnt));

    ctx.strokeStyle = 'rgba(250, 204, 21, 0.8)'; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(xStart, yBe); ctx.lineTo(xEnd, yBe); ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = '600 10.5px "JetBrains Mono", monospace';
    ctx.fillStyle = '#fbbf24'; ctx.fillText(`Limit ${ord.entry} (${ord.micros}M)`, xStart + 5, yEnt - 4);
    ctx.fillStyle = '#fde047'; ctx.fillText(`BE +1.5R: ${ord.be_trig}`, xStart + 5, yBe - 4);
    ctx.fillStyle = '#34d399'; ctx.fillText(`TP +2.5R: ${ord.tp}`, xStart + 5, yTp - 4);
    ctx.fillStyle = '#fb7185'; ctx.fillText(`SL: ${ord.sl}`, xStart + 5, ySl + 12);
  }

  // Session VWAP Line
  ctx.strokeStyle = '#c084fc'; ctx.lineWidth = 1.8; ctx.beginPath();
  let startedVwap = false;
  visibleBars.forEach((b, i) => {
    if (b.vwap === null || b.vwap < minP || b.vwap > maxP) return;
    const cx = i * stepX + 18, cy = yOf(b.vwap);
    if (!startedVwap) { ctx.moveTo(cx, cy); startedVwap = true; } else { ctx.lineTo(cx, cy); }
  });
  ctx.stroke();

  // TradingView Candlesticks
  visibleBars.forEach((b, i) => {
    const cx = i * stepX + 18;
    const isBull = b.close >= b.open;
    const col = isBull ? '#26a69a' : '#ef5350';
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = 1.25;
    ctx.beginPath(); ctx.moveTo(cx, yOf(b.high)); ctx.lineTo(cx, yOf(b.low)); ctx.stroke();
    const yTop = yOf(Math.max(b.open, b.close));
    const yBot = yOf(Math.min(b.open, b.close));
    const bw = Math.max(4, stepX * 0.62);
    ctx.fillRect(cx - bw / 2, yTop, bw, Math.max(2, yBot - yTop));
    if (i % 5 === 0) {
      ctx.fillStyle = '#64748b'; ctx.font = '10px "JetBrains Mono", monospace';
      ctx.fillText(b.time_vn, cx - 13, H - 7);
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
    const newsEl = document.getElementById('redNewsBadge');
    if (newsEl && data.today_red_news) {
      const evs = data.today_red_news.events || [];
      if (evs.length > 0) {
        newsEl.className = 'rule-chip news-alert';
        newsEl.textContent = `Tin Đỏ USD hôm nay: ${data.today_red_news.summary}`;
      } else {
        newsEl.className = 'rule-chip safe';
        newsEl.textContent = data.today_red_news.ok ? 'Lịch Tin Đỏ USD hôm nay: Sạch' : 'Lịch Tin Đỏ USD: Offline';
      }
    }

    renderSymbolPanel('left', data.left);
    renderSymbolPanel('right', data.right);
    renderAutoExecPanel(data.auto_exec_config, data.exec_logs, data.is_cloud_env, data.left, data.right, data.today_ny);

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
        elif parsed.path == "/api/health":
            now_t = time.time()
            home_ts = float(SYSTEM_HEALTH.get("home_node_last_ping_ts") or 0.0)
            health_payload = {
                "ok": int(SYSTEM_HEALTH.get("consecutive_errors", 0)) < 4,
                "node": "CLOUD" if IS_CLOUD_ENV else "HOME",
                "uptime_sec": round(now_t - float(SYSTEM_HEALTH.get("started_ts", now_t)), 1),
                "consecutive_errors": int(SYSTEM_HEALTH.get("consecutive_errors", 0)),
                "last_ok_age_sec": round(now_t - float(SYSTEM_HEALTH["last_ok_ts"]), 1) if SYSTEM_HEALTH.get("last_ok_ts") else None,
                "last_error": SYSTEM_HEALTH.get("last_error", ""),
                "home_node_age_sec": round(now_t - home_ts, 1) if home_ts > 0 else None,
                "red_news": fetch_today_red_news(),
            }
            data = json.dumps(health_payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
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
            LIVE_CACHE.clear()
            RAW_DF_CACHE.clear()
            data = json.dumps({"ok": True, "config": cfg, "logs": EXEC_LOG_HISTORY[:10], "is_cloud_env": IS_CLOUD_ENV}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/detect_telegram_chat":
            cfg = load_auto_exec_config()
            found_id = cfg.get("telegram_chat_id", "")
            if cfg.get("telegram_bot_token"):
                try:
                    upd_url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/getUpdates"
                    upd = json.loads(urllib.request.urlopen(upd_url, timeout=8).read().decode("utf-8"))
                    for item in reversed(upd.get("result", [])):
                        chat_obj = (item.get("message") or item.get("my_chat_member") or {}).get("chat", {})
                        if chat_obj.get("id"):
                            found_id = str(chat_obj["id"])
                            cfg = save_auto_exec_config({"telegram_chat_id": found_id})
                            LIVE_CACHE.clear()
                            break
                except Exception:
                    pass
            data = json.dumps({"ok": bool(found_id), "chat_id": found_id, "config": cfg, "logs": EXEC_LOG_HISTORY[:10], "is_cloud_env": IS_CLOUD_ENV}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/test_fire_order":
            dummy_order = {
                "dir": "LONG",
                "micros": 2,
                "entry": 27025.50,
                "sl": 26977.00,
                "tp": 27122.50,
                "be_trig": 27088.50,
                "risk_usd": 198.40,
                "tp_usd": 383.60,
            }
            dispatch_live_order_action("TEST_FIRE_LIMIT", "MNQ", dummy_order, time.strftime("%Y-%m-%d"), is_test=True)
            data = json.dumps({"ok": True, "config": load_auto_exec_config(), "logs": EXEC_LOG_HISTORY[:10], "is_cloud_env": IS_CLOUD_ENV}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/toggle_pause_today":
            today_ny = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
            cur_cfg = load_auto_exec_config()
            new_paused = "" if cur_cfg.get("paused_date") == today_ny else today_ny
            cfg = save_auto_exec_config({"paused_date": new_paused})
            LIVE_CACHE.clear()
            data = json.dumps({
                "ok": True,
                "paused_today": bool(new_paused),
                "today_ny": today_ny,
                "config": cfg,
                "logs": EXEC_LOG_HISTORY[:10],
                "is_cloud_env": IS_CLOUD_ENV,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/projectx_accounts":
            res = fetch_projectx_accounts(load_auto_exec_config())
            tradable = [a for a in (res.get("accounts") or []) if a.get("canTrade", True)]
            if res.get("ok") and len(tradable) == 1:
                save_auto_exec_config({"account_id": str(tradable[0].get("id", ""))})
                LIVE_CACHE.clear()
            data = json.dumps({
                **res,
                "config": load_auto_exec_config(),
                "logs": EXEC_LOG_HISTORY[:10],
                "is_cloud_env": IS_CLOUD_ENV,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/self_update":
            upd_res = _maybe_self_update_from_github(force=True)
            data = json.dumps(upd_res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/node_heartbeat":
            SYSTEM_HEALTH["home_node_last_ping_ts"] = time.time()
            SYSTEM_HEALTH["home_node_last_date"] = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
            SYSTEM_HEALTH["home_node_mode"] = str(body.get("mode") or "")
            SYSTEM_HEALTH["home_node_paused_date"] = str(body.get("paused_date") or "")
            data = json.dumps({"ok": True, "server_ts": round(time.time(), 1)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()


def _has_active_live_trade() -> bool:
    snap = LIVE_CACHE.get("V34_SAFE_MNQ_MES")
    if not snap:
        return True  # Wait until first live scan finishes before auto-restarting
    for jt in snap.get("journal") or []:
        if jt.get("is_latest_session") and (jt.get("order") or {}).get("state") in ("PENDING", "OPEN"):
            return True
    return False


def _schedule_process_restart(delay_sec: float = 1.5) -> None:
    threading.Timer(delay_sec, os._exit, args=(0,)).start()


def _maybe_self_update_from_github(force: bool = False) -> dict:
    """Safely fast-forward pull new GitHub commits, py_compile verify, notify Telegram, and restart systemd service."""
    if IS_CLOUD_ENV:
        return {"ok": False, "status": "SKIPPED_CLOUD"}
    if not (REPO_ROOT / ".git").exists():
        return {"ok": False, "status": "NO_GIT_REPO"}
    if not force and _has_active_live_trade():
        return {"ok": False, "status": "DEFERRED_ACTIVE_TRADE"}
    try:
        subprocess.run(["git", "fetch", "origin", "main", "--quiet"], cwd=str(REPO_ROOT), check=True, timeout=20)
        local_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), timeout=10).decode("utf-8").strip()
        remote_sha = subprocess.check_output(["git", "rev-parse", "origin/main"], cwd=str(REPO_ROOT), timeout=10).decode("utf-8").strip()
        if local_sha == remote_sha:
            return {"ok": True, "status": "UP_TO_DATE", "sha": local_sha[:7]}

        subprocess.run(["git", "pull", "--ff-only", "origin", "main"], cwd=str(REPO_ROOT), check=True, timeout=30)
        subprocess.run([sys.executable, "-m", "py_compile", str(REPO_ROOT / "live_mentor_bot.py")], check=True, timeout=15)
        new_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), timeout=10).decode("utf-8").strip()
        commit_msg = subprocess.check_output(["git", "log", "-1", "--oneline"], cwd=str(REPO_ROOT), timeout=10).decode("utf-8").strip()
        cfg = load_auto_exec_config()
        _send_telegram_text(
            cfg,
            f"🔄 *[CHROMEBOOK AUTO-UPDATE]*\n"
            f"• Đã kéo bản mới `{new_sha[:7]}` (`{commit_msg[:90]}`)\n"
            f"• Kiểm tra `py_compile` OK -> Khởi động lại trạm trong 5 giây!",
        )
        _schedule_process_restart(1.5)
        return {"ok": True, "status": "UPDATED_RESTARTING", "sha": new_sha[:7], "commit": commit_msg}
    except Exception as e:
        return {"ok": False, "status": "UPDATE_ERROR", "error": str(e)[:140]}


def _run_worker_guards_tick(now_ny: pd.Timestamp, cfg: dict, red_news: dict) -> None:
    """Handle daily Red-News heartbeat, FOMC 13:55 NY shield, 2-way Home watchdog, and Data-Blindness alerts."""
    hm = now_ny.hour * 100 + now_ny.minute
    date_ny = now_ny.strftime("%Y-%m-%d")
    is_weekday = now_ny.weekday() < 5
    if not is_weekday:
        return

    # 1) Pre-market Daily Heartbeat (09:15–09:29 NY) with USD Red-News schedule
    if 915 <= hm < 930:
        node_tag = "CLOUD" if IS_CLOUD_ENV else "HOME"
        hb_key = f"HEARTBEAT_{date_ny}_{node_tag}"
        if hb_key not in DISPATCHED_EVENTS:
            DISPATCHED_EVENTS.add(hb_key)
            _save_dispatched_events(DISPATCHED_EVENTS)
            pause_note = " | ⏸️ ĐANG KHÓA NÉ TIN BÃO" if cfg.get("paused_date") == date_ny else " | 🟢 Sẵn sàng quét OR15 lúc 09:45 NY"
            news_note = f"\n🔴 *TIN ĐỎ USD HÔM NAY:* `{red_news['summary']}`" if red_news.get("events") else "\n🟢 *Lịch Tin Đỏ USD hôm nay:* Sạch (không có tin High-Impact)"
            _send_telegram_text(
                cfg,
                f"💓 *[PRE-MARKET HEARTBEAT {date_ny}]*\n"
                f"Trạm `{'☁️ Cloud' if IS_CLOUD_ENV else '🏠 Nhà'}` đang online 100% (`{cfg.get('mode')}`{pause_note}).{news_note}",
            )

    # 2) FOMC 13:55–14:02 NY Hard Safety Guard
    if red_news.get("has_fomc") and (1355 <= hm <= 1402):
        fomc_key = f"FOMC_SHIELD_{date_ny}_{'CLOUD' if IS_CLOUD_ENV else 'HOME'}"
        if fomc_key not in DISPATCHED_EVENTS:
            DISPATCHED_EVENTS.add(fomc_key)
            _save_dispatched_events(DISPATCHED_EVENTS)
            _send_telegram_text(cfg, f"🔴 *[FOMC SHIELD 13:55 NY]* Sắp công bố lãi suất FOMC trong 5 phút! Hủy/đóng lệnh mở để tránh quét râu & luật News Topstep.")
        if not IS_CLOUD_ENV:
            run_exchange_eod_sweep(date_ny, reason="FOMC 14:00 NY", key_prefix="FOMC_SWEEP")

    # 3) Exchange EOD Forced Safety Sweep (15:45–16:10 NY)
    if 1545 <= hm <= 1610:
        run_exchange_eod_sweep(date_ny)

    # 4) Active NY session Data-Blindness alert + recovery + Cloud-to-Home Watchdog (09:30–15:45 NY)
    if 930 <= hm <= 1545:
        hour_bucket = hm // 100
        err_cnt = int(SYSTEM_HEALTH.get("consecutive_errors", 0))
        if err_cnt >= 4:
            blind_key = f"DATA_BLIND_{date_ny}_{hour_bucket}_{'CLOUD' if IS_CLOUD_ENV else 'HOME'}"
            if blind_key not in DISPATCHED_EVENTS:
                DISPATCHED_EVENTS.add(blind_key)
                _save_dispatched_events(DISPATCHED_EVENTS)
                SYSTEM_HEALTH["data_blind_alerted"] = True
                _send_telegram_text(
                    cfg,
                    f"🚨 *[CẢNH BÁO MÙ DATA]* Trạm `{'Cloud' if IS_CLOUD_ENV else 'Nhà'}` lỗi tải dữ liệu `{err_cnt}` nhịp liên tiếp!\n"
                    f"Chi tiết: `{SYSTEM_HEALTH.get('last_error', 'unknown')}`",
                )
        elif SYSTEM_HEALTH.get("data_blind_alerted") and err_cnt == 0:
            SYSTEM_HEALTH["data_blind_alerted"] = False
            _send_telegram_text(cfg, "✅ *[KHÔI PHỤC DATA]* Nguồn nến MNQ/MES đã kết nối lại bình thường.")

        if IS_CLOUD_ENV:
            home_ts = float(SYSTEM_HEALTH.get("home_node_last_ping_ts") or 0.0)
            if home_ts > 0 and SYSTEM_HEALTH.get("home_node_last_date") == date_ny and (time.time() - home_ts) > 720.0:
                down_key = f"HOME_WATCHDOG_{date_ny}_{hour_bucket}"
                if down_key not in DISPATCHED_EVENTS:
                    DISPATCHED_EVENTS.add(down_key)
                    _save_dispatched_events(DISPATCHED_EVENTS)
                    _send_telegram_text(
                        cfg,
                        "⚠️ *[CẢNH BÁO TRẠM NHÀ OFFLINE]* Cloud không nhận được tín hiệu từ Chromebook quá 12 phút trong phiên Mỹ! Hãy kiểm tra Wi-Fi / nguồn điện trạm nhà.",
                        force=True,
                    )


def _precision_clock_worker() -> None:
    """Wall-clock second-synchronized scanner: fires at :01.5 after every 5m bar close & handles heartbeat, Red News, Watchdog + EOD sweep."""
    cloud_url = os.environ.get("RENDER_EXTERNAL_URL") or "https://topstep-night-sniper-v34.onrender.com"
    last_update_check_ts = 0.0
    last_cloud_ping_ts = 0.0
    while True:
        now_ny = pd.Timestamp.now(tz="America/New_York")
        hm = now_ny.hour * 100 + now_ny.minute
        date_ny = now_ny.strftime("%Y-%m-%d")
        is_weekday = now_ny.weekday() < 5

        if is_weekday and (845 <= hm <= 1615):
            now = time.time()
            rem = now % 15.0
            target_offset = 1.5
            wait_s = (target_offset - rem) if rem < target_offset else (15.0 - rem + target_offset)
            time.sleep(max(0.5, wait_s))
            now_ny = pd.Timestamp.now(tz="America/New_York")
            date_ny = now_ny.strftime("%Y-%m-%d")
        else:
            time.sleep(60.0)
            now_ny = pd.Timestamp.now(tz="America/New_York")
            date_ny = now_ny.strftime("%Y-%m-%d")

        cfg = load_auto_exec_config()
        red_news = fetch_today_red_news(date_ny)
        try:
            snap = fetch_dual_live_and_journal(method_key="V34_SAFE", pair_mode="MNQ_MES")
            LIVE_CACHE["V34_SAFE_MNQ_MES"] = snap
            LIVE_CACHE_TS["V34_SAFE_MNQ_MES"] = time.time()
            SYSTEM_HEALTH["consecutive_errors"] = 0
            SYSTEM_HEALTH["last_ok_ts"] = time.time()
            SYSTEM_HEALTH["last_error"] = ""
        except Exception as e:
            SYSTEM_HEALTH["consecutive_errors"] = int(SYSTEM_HEALTH.get("consecutive_errors", 0)) + 1
            SYSTEM_HEALTH["last_error"] = str(e)[:160]

        try:
            _run_worker_guards_tick(now_ny, cfg, red_news)
            if not IS_CLOUD_ENV:
                now_ts = time.time()
                if (now_ts - last_cloud_ping_ts) >= 180.0:
                    last_cloud_ping_ts = now_ts
                    try:
                        hb_body = json.dumps({"node": "HOME", "mode": cfg.get("mode"), "paused_date": cfg.get("paused_date")}).encode("utf-8")
                        req = urllib.request.Request(
                            f"{cloud_url}/api/node_heartbeat",
                            data=hb_body,
                            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (TopstepNightSniperHome/3.4)"},
                            method="POST",
                        )
                        urllib.request.urlopen(req, timeout=10).read()
                    except Exception:
                        pass
                if AUTO_SELF_UPDATE and (now_ts - last_update_check_ts) >= 120.0:
                    last_update_check_ts = now_ts
                    _maybe_self_update_from_github(force=False)
        except Exception:
            pass


if __name__ == "__main__":
    threading.Thread(target=_precision_clock_worker, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), MentorRequestHandler)
    print(f"🚀 Topstep 50K Night Sniper v3.4 (MNQ + MES) running 24/7 at http://localhost:{PORT} (IS_CLOUD_ENV={IS_CLOUD_ENV})")
    server.serve_forever()
