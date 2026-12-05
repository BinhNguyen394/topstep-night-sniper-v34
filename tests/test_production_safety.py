"""Comprehensive automated production-safety & Topstep 50K compliance tests for live_mentor_bot.py."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import live_mentor_bot as bot


def _make_5m_day(date_str: str, base_price: float = 20000.0, trend_up: bool = True) -> pd.DataFrame:
    """Build a synthetic 5m trading session (NY 09:00..16:00) with enough warmup for EMA600/ATR."""
    start_ny = pd.Timestamp(f"{date_str} 09:00:00", tz="America/New_York")
    # Prepend 600 prior bars so EMA200/EMA600 are stable and aligned
    warmup_idx = pd.date_range(start_ny - pd.Timedelta(minutes=5 * 600), periods=600, freq="5min", tz="America/New_York")
    sess_idx = pd.date_range(start_ny, periods=85, freq="5min", tz="America/New_York")  # 09:00 .. 16:00
    full_idx = warmup_idx.append(sess_idx)
    n = len(full_idx)
    drift = np.linspace(-350.0, 0.0, 600) if trend_up else np.linspace(350.0, 0.0, 600)
    sess_drift = np.linspace(0.0, 60.0 if trend_up else -60.0, len(sess_idx))
    closes = base_price + np.concatenate([drift, sess_drift])
    opens = np.roll(closes, 1)
    opens[0] = closes[0]
    highs = np.maximum(opens, closes) + 4.0
    lows = np.minimum(opens, closes) - 4.0
    vols = np.full(n, 1500.0)
    df = pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
        index=full_idx,
    )
    df["date_ny"] = df.index.date
    df["hhmm"] = df.index.hour * 100 + df.index.minute
    return bot.prepare_session_dataframe(df)


class _IsolatedStateMixin:
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self._tmpdir.name)
        self._orig_cfg_path = bot.EXEC_CONFIG_PATH
        self._orig_disp_path = bot.DISPATCHED_PATH
        self._orig_disp_set = set(bot.DISPATCHED_EVENTS)
        self._orig_is_cloud = bot.IS_CLOUD_ENV
        self._orig_px_cache = copy.deepcopy(bot.PROJECTX_SESSION_CACHE)
        self._orig_logs = list(bot.EXEC_LOG_HISTORY)

        bot.EXEC_CONFIG_PATH = tmp / "config.json"
        bot.DISPATCHED_PATH = tmp / "dispatched.json"
        bot.DISPATCHED_EVENTS.clear()
        bot.IS_CLOUD_ENV = False
        bot.PROJECTX_SESSION_CACHE = {"token": "", "ts": 0.0, "contracts": {}, "contracts_ts": 0.0, "active_orders": {}}
        bot.EXEC_LOG_HISTORY.clear()

    def tearDown(self) -> None:
        bot.EXEC_CONFIG_PATH = self._orig_cfg_path
        bot.DISPATCHED_PATH = self._orig_disp_path
        bot.DISPATCHED_EVENTS.clear()
        bot.DISPATCHED_EVENTS.update(self._orig_disp_set)
        bot.IS_CLOUD_ENV = self._orig_is_cloud
        bot.PROJECTX_SESSION_CACHE = self._orig_px_cache
        bot.EXEC_LOG_HISTORY[:] = self._orig_logs
        self._tmpdir.cleanup()


class TestProductionSafety(_IsolatedStateMixin, unittest.TestCase):
    def test_persistent_dedup_survives_restart(self) -> None:
        bot.save_auto_exec_config({"mode": "TELEGRAM_MANUAL", "telegram_bot_token": "", "telegram_chat_id": ""})
        order = {"dir": "LONG", "micros": 2, "entry": 20100.25, "sl": 20050.25, "orig_sl": 20050.25, "tp": 20200.25, "be_trig": 20165.25, "risk_usd": 195.0, "tp_usd": 395.0}
        res1 = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order, "2026-12-02")
        self.assertEqual(res1["action"], "PLACE_LIMIT")

        # Simulate process restart by reloading DISPATCHED_EVENTS from disk
        reloaded = bot._load_dispatched_events()
        bot.DISPATCHED_EVENTS.clear()
        bot.DISPATCHED_EVENTS.update(reloaded)

        res2 = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order, "2026-12-02")
        self.assertEqual(res2["status"], "ALREADY_DISPATCHED")

    def test_pause_tonight_blocks_place_without_poisoning_unpause(self) -> None:
        today_ny = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
        bot.save_auto_exec_config({"mode": "LOCAL_PROJECTX_API", "paused_date": today_ny, "account_id": "999", "projectx_user": "u", "projectx_api_key": "k"})
        order = {"dir": "SHORT", "micros": 1, "entry": 20200.0, "sl": 20260.0, "orig_sl": 20260.0, "tp": 20080.0, "be_trig": 20122.0, "risk_usd": 122.2, "tp_usd": 237.8}

        with mock.patch.object(bot, "_projectx_post") as m_post:
            res_paused = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order, today_ny)
            self.assertEqual(res_paused["status"], "PAUSED_TONIGHT")
            m_post.assert_not_called()

        # Unpause mid-session -> PLACE_LIMIT should NOT be poisoned by PAUSED_TONIGHT
        bot.save_auto_exec_config({"paused_date": ""})
        with mock.patch.object(bot, "_projectx_post") as m_post:
            def fake_post(base, path, body, token=None):
                if path == "/api/Auth/loginKey":
                    return {"success": True, "errorCode": 0, "token": "jwt1"}
                if path == "/api/Contract/search":
                    return {"success": True, "contracts": [{"id": "CON.F.US.MNQ.Z26", "name": "MNQZ26", "activeContract": True}]}
                if path in ("/api/Order/searchOpen", "/api/Position/searchOpen"):
                    return {"success": True, "orders": [], "positions": []}
                if path == "/api/Order/place":
                    return {"success": True, "errorCode": 0, "orderId": 4242}
                raise AssertionError(path)
            m_post.side_effect = fake_post
            res_live = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order, today_ny)
            self.assertEqual(res_live["results"]["projectx_api"], "OK_ORDER_4242")

    def test_projectx_lifecycle_contract_roll_duplicate_guard_and_cloud_block(self) -> None:
        today_ny = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
        bot.save_auto_exec_config({"mode": "LOCAL_PROJECTX_API", "account_id": "12345", "projectx_user": "usr", "projectx_api_key": "key"})

        # 1) _px_check_ok catches success=False / errorCode!=0
        with self.assertRaises(RuntimeError):
            bot._px_check_ok({"success": False, "errorCode": 4, "errorMessage": "Order rejected"}, "Order/place")

        # 2) Contract roll chooses activeContract=True
        with mock.patch.object(bot, "_projectx_post") as m_post:
            m_post.side_effect = [
                {"success": True, "errorCode": 0, "token": "jwt_abc"},
                {"success": True, "contracts": [
                    {"id": "CON.F.US.MNQ.Z26", "name": "MNQZ26", "symbolId": "F.US.MNQ", "activeContract": False},
                    {"id": "CON.F.US.MNQ.H27", "name": "MNQH27", "symbolId": "F.US.MNQ", "activeContract": True},
                ]},
            ]
            tok, cid = bot._get_projectx_jwt_and_contract(bot.load_auto_exec_config(), "MNQ")
            self.assertEqual(tok, "jwt_abc")
            self.assertEqual(cid, "CON.F.US.MNQ.H27")

        # 3) Exchange duplicate check blocks Order/place when open order/position exists
        order = {"dir": "LONG", "micros": 2, "entry": 20100.0, "sl": 20060.0, "orig_sl": 20060.0, "tp": 20180.0, "be_trig": 20152.0, "risk_usd": 164.4, "tp_usd": 315.6}
        with mock.patch.object(bot, "_projectx_post") as m_post:
            m_post.side_effect = [
                {"success": True, "orders": [{"id": 777, "contractId": cid, "type": 1}]},
                {"success": True, "positions": []},
            ]
            res_dup = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order, today_ny)
            self.assertEqual(res_dup["results"]["projectx_api"], "BLOCKED_EXISTING_EXCHANGE_ORDER_OR_POS")

        # 4) MOVE_SL_BREAKEVEN -> Order/modify, ORDER_EXPIRED -> Order/cancel, EOD sweep -> closeContract
        order_be = dict(order, entry=20101.0, sl=20102.25)
        with mock.patch.object(bot, "_projectx_post") as m_post:
            calls = []
            def track(base, path, body, token=None):
                calls.append((path, body))
                if path == "/api/Order/searchOpen":
                    return {"success": True, "orders": [{"id": 888, "contractId": cid, "type": 4}]}
                if path == "/api/Position/searchOpen":
                    return {"success": True, "positions": [{"contractId": cid, "size": 2}]}
                return {"success": True, "errorCode": 0}
            m_post.side_effect = track
            r_be = bot.dispatch_live_order_action("MOVE_SL_BREAKEVEN", "MNQ", order_be, today_ny)
            self.assertEqual(r_be["results"]["projectx_api"], "MOVED_BE_888")
            self.assertEqual(calls[-1][0], "/api/Order/modify")
            self.assertEqual(calls[-1][1]["stopPrice"], 20102.25)

            r_exp = bot.dispatch_live_order_action("ORDER_EXPIRED", "MNQ", order_be, today_ny)
            self.assertEqual(r_exp["results"]["projectx_api"], "CANCELLED_888")
            self.assertTrue(any(p == "/api/Order/cancel" for p, _ in calls))

            r_sweep = bot.run_exchange_eod_sweep(today_ny)
            self.assertEqual(r_sweep, "SWEPT_C1_P1")
            self.assertTrue(any(p == "/api/Position/closeContract" for p, _ in calls))

        # 5) IS_CLOUD_ENV hard-blocks Account/search, Order/place, and EOD sweep, while RENDER_EXTERNAL_URL alone stays local
        import subprocess
        env_local = dict(**__import__("os").environ, RENDER_EXTERNAL_URL="https://topstep-night-sniper-v34.onrender.com")
        env_local.pop("RENDER", None)
        env_local.pop("RENDER_SERVICE_ID", None)
        env_local.pop("RENDER_INSTANCE_ID", None)
        chk_local = subprocess.run([sys.executable, "-c", "import live_mentor_bot as b; assert not b.IS_CLOUD_ENV"], env=env_local, cwd=str(ROOT))
        self.assertEqual(chk_local.returncode, 0)
        env_cloud = dict(env_local, RENDER="true")
        chk_cloud = subprocess.run([sys.executable, "-c", "import live_mentor_bot as b; assert b.IS_CLOUD_ENV"], env=env_cloud, cwd=str(ROOT))
        self.assertEqual(chk_cloud.returncode, 0)
        bot.IS_CLOUD_ENV = True
        self.assertIn("BLOCKED_ON_CLOUD_IP", bot.fetch_projectx_accounts()["error"])
        self.assertEqual(bot.run_exchange_eod_sweep("2026-12-03"), "SKIPPED_CLOUD_IP")
        with mock.patch.object(bot, "_projectx_post") as m_post:
            r_cloud = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", dict(order, entry=20500.0), today_ny)
            self.assertEqual(r_cloud["results"]["projectx_api"], "BLOCKED_ON_CLOUD_IP")
            m_post.assert_not_called()

    def test_scan_day_expires_pending_at_1545_and_vwap_causal(self) -> None:
        df = _make_5m_day("2026-12-01", base_price=20000.0, trend_up=True)
        vwap_mid = float(df["vwap"].iloc[-40])
        df2 = df.copy()
        df2.iloc[-1, df2.columns.get_loc("volume")] = 9999999.0
        df2 = bot.prepare_session_dataframe(df2.drop(columns=["tp_vol", "vol_clean", "cum_tp_vol", "cum_vol", "vwap"]))
        self.assertAlmostEqual(vwap_mid, float(df2["vwap"].iloc[-40]), places=9)

        # Deterministic synthetic FVG LONG breakout at 15:40 NY (only 1 bar left before 15:45 NY EOD cutoff)
        sub = df[df["date_ny"] == df["date_ny"].iloc[-1]].copy()
        # Set OR15 bars (09:30..09:40) tight around 20000..20010
        for idx_ts in sub.index:
            hm = int(sub.loc[idx_ts, "hhmm"])
            sub.loc[idx_ts, ["open", "high", "low", "close"]] = [20002.0, 20005.0, 20000.0, 20004.0]
            sub.loc[idx_ts, ["ema_fast", "ema_slow", "ema200", "ema600", "vwap"]] = [20004.0, 20002.0, 19990.0, 19950.0, 19995.0]
            sub.loc[idx_ts, ["atr", "atr_slow"]] = [12.0, 12.0]
            if hm <= 940:
                sub.loc[idx_ts, ["high", "low"]] = [20006.0, 19999.0]
        # Inject a clean bullish FVG inside window [945..1330] whose gap never fills by expiry -> EXPIRED
        ts_all = list(sub.index)
        sig_pos = [idx for idx, t in enumerate(ts_all) if t.hour * 100 + t.minute == 1320][0]
        sub.iloc[sig_pos - 2, sub.columns.get_loc("high")] = 20008.0
        sub.iloc[sig_pos - 1, sub.columns.get_loc("low")] = 20008.5
        sub.iloc[sig_pos - 1, sub.columns.get_loc("high")] = 20020.0
        sub.iloc[sig_pos, sub.columns.get_loc("low")] = 20015.0  # FVG = [20008.0 .. 20015.0]
        sub.iloc[sig_pos, sub.columns.get_loc("close")] = 20022.0
        sub.iloc[sig_pos, sub.columns.get_loc("high")] = 20024.0
        for k in range(sig_pos + 1, len(sub)):
            sub.iloc[k, sub.columns.get_loc("low")] = 20020.0  # stays above entry=20015.0
            sub.iloc[k, sub.columns.get_loc("high")] = 20030.0
            sub.iloc[k, sub.columns.get_loc("close")] = 20025.0

        res = bot._scan_day_session(sub, sub["date_ny"].iloc[-1], "NQ=F", 2.0, "MNQ", "MNQ")
        self.assertIsNotNone(res["order"])
        self.assertEqual(res["order"]["state"], "EXPIRED")
        self.assertEqual(res["order"]["entry"] % 0.25, 0.0)

    def test_live_session_signal_sort_prevents_orphan_and_fires_order_expired(self) -> None:
        bot.save_auto_exec_config({"mode": "TELEGRAM_MANUAL", "telegram_bot_token": "", "telegram_chat_id": ""})
        now_ny = pd.Timestamp.now(tz="America/New_York")
        d_str = now_ny.strftime("%Y-%m-%d")
        df_full = _make_5m_day(d_str)
        df_dummy = df_full[df_full["date_ny"] == now_ny.date()].copy()
        sig_mes = (now_ny - pd.Timedelta(minutes=6)).isoformat()
        sig_mnq = (now_ny - pd.Timedelta(minutes=2)).isoformat()
        fill_mnq = (now_ny - pd.Timedelta(minutes=1)).isoformat()

        # Simulate today's scan where MES signalled FIRST PENDING (placed earlier),
        # and MNQ signalled SECOND and already filled.
        # Live-session signal_ts ordering MUST keep MES as accepted_first so MES limit order isn't orphaned!
        mes_scan = {
            "short_sym": "MES", "sym_label": "MES", "or_locked": True, "or_high": 5800.0, "or_low": 5790.0,
            "r2_text": "UP", "r2_explain": "", "r3_explain": "", "bars": [], "timeline": [],
            "order": {
                "dir": "LONG", "state": "PENDING", "micros": 4, "entry": 5805.25, "sl": 5796.25,
                "orig_sl": 5796.25, "tp": 5823.25, "be_trig": 5817.0, "risk_usd": 188.8, "tp_usd": 351.2,
                "signal_ts": sig_mes, "fill_ts": None, "exit_ts": None, "be_moved": False,
            },
        }
        mnq_scan = {
            "short_sym": "MNQ", "sym_label": "MNQ", "or_locked": True, "or_high": 20100.0, "or_low": 20050.0,
            "r2_text": "UP", "r2_explain": "", "r3_explain": "", "bars": [], "timeline": [],
            "order": {
                "dir": "LONG", "state": "OPEN", "micros": 2, "entry": 20110.0, "sl": 20065.0,
                "orig_sl": 20065.0, "tp": 20200.0, "be_trig": 20168.5, "risk_usd": 184.4, "tp_usd": 355.6,
                "signal_ts": sig_mnq, "fill_ts": fill_mnq, "exit_ts": None, "be_moved": False,
            },
        }

        dispatched_calls = []
        orig_dispatch = bot.dispatch_live_order_action

        def spy_dispatch(action, sym, o, ds, is_test=False):
            dispatched_calls.append((action, sym))
            return orig_dispatch(action, sym, o, ds, is_test=is_test)

        with mock.patch.object(bot, "_get_symbol_df", return_value=df_dummy), \
             mock.patch.object(bot, "_scan_day_session", side_effect=[mnq_scan, mes_scan]), \
             mock.patch.object(bot, "dispatch_live_order_action", side_effect=spy_dispatch):
            snap = bot.fetch_dual_live_and_journal()
            self.assertEqual(len(snap["journal"]), 1)
            self.assertEqual(snap["journal"][0]["sym"], "MES")
            self.assertIn(("PLACE_LIMIT", "MES"), dispatched_calls)

        # Yahoo basis-drift stability: same signal_ts with 0.5pt drifted entry/sl MUST NOT re-fire PLACE_LIMIT!
        drifted_mes = copy.deepcopy(mes_scan["order"])
        drifted_mes["entry"] = 5805.75
        drifted_mes["orig_sl"] = 5796.75
        res_drift = bot.dispatch_live_order_action("PLACE_LIMIT", "MES", drifted_mes, d_str)
        self.assertEqual(res_drift["status"], "ALREADY_DISPATCHED")

        # Now MES expires (even with drifted price) AND a 50-minute stale MNQ PENDING becomes day_cands[0]:
        # ORDER_EXPIRED MUST fire for MES, while stale >15m MNQ PENDING MUST NOT fire zombie PLACE_LIMIT!
        mes_exp = copy.deepcopy(mes_scan)
        mes_exp["order"]["state"] = "EXPIRED"
        mes_exp["order"]["entry"] = 5805.75
        mnq_stale = copy.deepcopy(mnq_scan)
        mnq_stale["order"]["state"] = "PENDING"
        mnq_stale["order"]["fill_ts"] = None
        mnq_stale["order"]["signal_ts"] = (now_ny - pd.Timedelta(minutes=50)).isoformat()
        dispatched_calls.clear()
        with mock.patch.object(bot, "_get_symbol_df", return_value=df_dummy), \
             mock.patch.object(bot, "_scan_day_session", side_effect=[mnq_stale, mes_exp]), \
             mock.patch.object(bot, "dispatch_live_order_action", side_effect=spy_dispatch):
            bot.fetch_dual_live_and_journal()
            self.assertIn(("ORDER_EXPIRED", "MES"), dispatched_calls)
            self.assertNotIn(("PLACE_LIMIT", "MNQ"), dispatched_calls)

    def test_projectx_be_missing_stop_fallback_and_live_bars_fallback(self) -> None:
        today_ny = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
        bot.save_auto_exec_config({"mode": "LOCAL_PROJECTX_API", "account_id": "12345", "projectx_user": "usr", "projectx_api_key": "key"})
        bot.PROJECTX_SESSION_CACHE = {"token": "jwt1", "ts": 9e9, "contracts": {"MNQ": "CON.F.US.MNQ.Z26"}, "contracts_ts": 9e9, "active_orders": {}}

        order_be = {"dir": "LONG", "micros": 2, "entry": 20300.0, "sl": 20301.25, "orig_sl": 20260.0, "tp": 20380.0, "be_trig": 20352.0, "risk_usd": 164.4, "tp_usd": 315.6}
        # If no Stop order is found in searchOpen while position is STILL open, must place a protective Stop at BE price!
        with mock.patch.object(bot, "_projectx_post") as m_post:
            placed_payloads = []
            def track(base, path, body, token=None):
                if path == "/api/Order/searchOpen":
                    return {"success": True, "orders": []}
                if path == "/api/Position/searchOpen":
                    return {"success": True, "positions": [{"contractId": "CON.F.US.MNQ.Z26", "size": 2}]}
                if path == "/api/Order/place":
                    placed_payloads.append(body)
                    return {"success": True, "errorCode": 0, "orderId": 9911}
                raise AssertionError(path)
            m_post.side_effect = track
            res = bot.dispatch_live_order_action("MOVE_SL_BREAKEVEN", "MNQ", order_be, today_ny)
            self.assertEqual(res["results"]["projectx_api"], "PLACED_BE_STOP_9911")
            self.assertEqual(placed_payloads[0]["type"], 4)
            self.assertEqual(placed_payloads[0]["side"], 1)  # Sell Stop for LONG
            self.assertEqual(placed_payloads[0]["stopPrice"], 20301.25)

        # Verify Position Brackets errorCode 2 guidance surfaces cleanly
        order_err2 = dict(order_be, entry=20400.0)
        with mock.patch.object(bot, "_projectx_post") as m_post:
            m_post.side_effect = [
                {"success": True, "orders": []},
                {"success": True, "positions": []},
                {"success": False, "errorCode": 2, "errorMessage": "Brackets cannot be used with Position Brackets"},
            ]
            res_err = bot.dispatch_live_order_action("PLACE_LIMIT", "MNQ", order_err2, today_ny)
            self.assertIn("Auto OCO Brackets", res_err["results"]["projectx_api"])

        # Verify _dl_projectx_live_bars retries live=True when live=False returns empty
        with mock.patch.object(bot, "_projectx_post") as m_post:
            m_post.side_effect = [
                {"success": True, "bars": []},
                {"success": True, "bars": [{"t": f"{today_ny}T14:30:00Z", "o": 20100.0, "h": 20105.0, "l": 20099.0, "c": 20104.0, "v": 500.0}]},
            ]
            df_px = bot._dl_projectx_live_bars("MNQ")
            self.assertIsNotNone(df_px)
            self.assertEqual(len(df_px), 1)
            self.assertEqual(m_post.call_args_list[0].args[2]["live"], False)
            self.assertEqual(m_post.call_args_list[1].args[2]["live"], True)

    def test_self_update_defers_active_trade_and_restarts_safely(self) -> None:
        orig_cache = dict(bot.LIVE_CACHE)
        try:
            bot.LIVE_CACHE["V34_SAFE_MNQ_MES"] = {"journal": [{"is_latest_session": True, "order": {"state": "OPEN"}}]}
            res_def = bot._maybe_self_update_from_github(force=False)
            self.assertEqual(res_def["status"], "DEFERRED_ACTIVE_TRADE")

            bot.LIVE_CACHE["V34_SAFE_MNQ_MES"] = {"journal": [{"is_latest_session": True, "order": {"state": "CLOSED_TP"}}]}
            with mock.patch.object(bot.subprocess, "run") as m_run, \
                 mock.patch.object(bot.subprocess, "check_output", side_effect=[b"aaaa111\n", b"bbbb222\n", b"bbbb222\n", b"bbbb222 fix\n"]), \
                 mock.patch.object(bot, "_schedule_process_restart") as m_restart:
                res_upd = bot._maybe_self_update_from_github(force=False)
                self.assertEqual(res_upd["status"], "UPDATED_RESTARTING")
                self.assertEqual(res_upd["sha"], "bbbb222")
                self.assertTrue(any("py_compile" in str(c) for c in m_run.call_args_list))
                m_restart.assert_called_once()
        finally:
            bot.LIVE_CACHE.clear()
            bot.LIVE_CACHE.update(orig_cache)

    def test_telegram_markdown_http400_retries_plaintext(self) -> None:
        cfg = {"telegram_bot_token": "tok", "telegram_chat_id": "123"}
        resp_ok = mock.MagicMock()
        resp_ok.status = 200
        resp_ok.__enter__.return_value = resp_ok
        err_400 = bot.urllib.error.HTTPError("https://api.telegram.org", 400, "Bad Request", {}, None)
        sent_bodies = []

        def fake_open(req, timeout=8):
            sent_bodies.append(json.loads(req.data.decode("utf-8")))
            if len(sent_bodies) == 1:
                raise err_400
            return resp_ok

        with mock.patch.object(bot.urllib.request, "urlopen", side_effect=fake_open):
            out = bot._send_telegram_text(cfg, "Trạng thái: *PLACE_LIMIT*")
            self.assertEqual(out, "HTTP_200")
            self.assertEqual(sent_bodies[0].get("parse_mode"), "Markdown")
            self.assertNotIn("parse_mode", sent_bodies[1])

    def test_real_live_journal_topstep_50k_audit(self) -> None:
        """Audit actual current live journal output against every Topstep 50K compliance rule."""
        snap = bot.fetch_dual_live_and_journal(method_key="V34_SAFE", pair_mode="MNQ_MES")
        self.assertIn("today_ny", snap)
        self.assertIn("today_red_news", snap)
        journal = snap["journal"]
        self.assertGreater(len(journal), 0)

        by_day: dict[str, list[dict]] = {}
        for t in journal:
            o = t["order"]
            # Tick accuracy (0.25)
            for k in ("entry", "sl", "orig_sl", "tp", "be_trig"):
                val = float(o[k])
                self.assertAlmostEqual(round(val / 0.25) * 0.25, val, places=6, msg=f"{t['id']} {k}={val}")
            # Sizing, risk cap & exact 1.3R BE / 2.0R TP symmetry even when SL is clamped at -$200
            self.assertTrue(1 <= int(o["micros"]) <= 6, msg=f"{t['id']} micros={o['micros']}")
            self.assertLessEqual(float(o["risk_usd"]), 200.0, msg=f"{t['id']} risk={o['risk_usd']}")
            sl_pts = abs(float(o["entry"]) - float(o["orig_sl"]))
            tp_r = abs(float(o["tp"]) - float(o["entry"])) / sl_pts
            be_r = abs(float(o["be_trig"]) - float(o["entry"])) / sl_pts
            self.assertTrue(1.24 <= be_r <= 1.36, msg=f"{t['id']} be_R={be_r:.2f}")
            self.assertTrue(1.94 <= tp_r <= 2.06, msg=f"{t['id']} tp_R={tp_r:.2f}")
            self.assertLessEqual(float(o["tp_usd"]), 405.0, msg=f"{t['id']} tp_usd={o['tp_usd']}")
            # EOD check <= 15:45 NY
            if o.get("exit_ts"):
                ex_ny = pd.Timestamp(o["exit_ts"]).tz_convert("America/New_York")
                self.assertLessEqual(ex_ny.hour * 100 + ex_ny.minute, 1550)
            by_day.setdefault(t["date"], []).append(t)

        # Daily No-Overlap + 1-Loss Stop + 55% Consistency (< $1,650)
        for d_str, trades in by_day.items():
            daily_pnl = sum(float(t["order"].get("realized_usd") or 0.0) for t in trades)
            self.assertLess(daily_pnl, 1650.0, msg=f"{d_str} exceeds Consistency 55% ceiling: {daily_pnl}")
            if len(trades) > 1:
                ordered = sorted(trades, key=lambda x: pd.Timestamp(x["order"].get("fill_ts") or x["order"].get("signal_ts")))
                t1, t2 = ordered[0]["order"], ordered[1]["order"]
                self.assertNotEqual(t1["state"], "CLOSED_SL", msg=f"{d_str} violated 1-Loss Stop")
                self.assertGreater(pd.Timestamp(t2["fill_ts"]), pd.Timestamp(t1["exit_ts"]), msg=f"{d_str} violated No-Overlap")

    def test_red_news_fomc_shield_and_data_blindness_watchdog(self) -> None:
        orig_health = copy.deepcopy(bot.SYSTEM_HEALTH)
        orig_news = copy.deepcopy(bot.NEWS_CALENDAR_CACHE)
        try:
            bot.NEWS_CALENDAR_CACHE = {
                "ts": bot.time.time(),
                "raw": [
                    {"country": "USD", "impact": "High", "date": "2026-12-16T08:30:00-05:00", "title": "CPI m/m"},
                    {"country": "USD", "impact": "High", "date": "2026-12-16T14:00:00-05:00", "title": "FOMC Statement"},
                    {"country": "EUR", "impact": "High", "date": "2026-12-16T09:00:00-05:00", "title": "ECB Rate"},
                ],
            }
            news = bot.fetch_today_red_news("2026-12-16")
            self.assertTrue(news["ok"])
            self.assertTrue(news["has_fomc"])
            self.assertEqual(len(news["events"]), 2)

            cfg = {"mode": "LOCAL_PROJECTX_API", "telegram_bot_token": "tok", "telegram_chat_id": "123"}
            sent = []

            def fake_tg(c, txt, force=False):
                sent.append((txt, force))
                return "HTTP_200"

            with mock.patch.object(bot, "_send_telegram_text", side_effect=fake_tg), \
                 mock.patch.object(bot, "run_exchange_eod_sweep", return_value="SWEPT_C0_P1") as m_sweep:
                # 1) Pre-market heartbeat includes Red-News summary
                bot._run_worker_guards_tick(pd.Timestamp("2026-12-16 09:20:00", tz="America/New_York"), cfg, news)
                self.assertTrue(any("CPI m/m" in msg and "FOMC Statement" in msg for msg, _ in sent))

                # 2) FOMC 13:55 NY shield alerts & sweeps open exchange orders/positions
                bot._run_worker_guards_tick(pd.Timestamp("2026-12-16 13:55:00", tz="America/New_York"), cfg, news)
                m_sweep.assert_called_once()
                self.assertTrue(any("FOMC SHIELD" in msg for msg, _ in sent))

                # 3) Data blindness (4 consecutive errors) fires alert -> recovery clears it
                bot.SYSTEM_HEALTH["consecutive_errors"] = 4
                bot.SYSTEM_HEALTH["last_error"] = "Yahoo timeout"
                bot._run_worker_guards_tick(pd.Timestamp("2026-12-16 10:15:00", tz="America/New_York"), cfg, news)
                self.assertTrue(bot.SYSTEM_HEALTH["data_blind_alerted"])
                self.assertTrue(any("MÙ DATA" in msg for msg, _ in sent))

                bot.SYSTEM_HEALTH["consecutive_errors"] = 0
                bot._run_worker_guards_tick(pd.Timestamp("2026-12-16 10:16:00", tz="America/New_York"), cfg, news)
                self.assertFalse(bot.SYSTEM_HEALTH["data_blind_alerted"])
                self.assertTrue(any("KHÔI PHỤC DATA" in msg for msg, _ in sent))

                # 4) Cloud Watchdog detects silent Home Chromebook > 12m during NY session
                bot.IS_CLOUD_ENV = True
                bot.SYSTEM_HEALTH["home_node_last_ping_ts"] = bot.time.time() - 800.0
                bot.SYSTEM_HEALTH["home_node_last_date"] = "2026-12-16"
                bot._run_worker_guards_tick(pd.Timestamp("2026-12-16 10:20:00", tz="America/New_York"), cfg, news)
                self.assertTrue(any("TRẠM NHÀ OFFLINE" in msg and force for msg, force in sent))
        finally:
            bot.SYSTEM_HEALTH.clear()
            bot.SYSTEM_HEALTH.update(orig_health)
            bot.NEWS_CALENDAR_CACHE.clear()
            bot.NEWS_CALENDAR_CACHE.update(orig_news)

    def test_atomic_save_and_corrupt_basis_graft_rejected(self) -> None:
        cfg = bot.save_auto_exec_config({"telegram_chat_id": "98765"})
        self.assertEqual(cfg["telegram_chat_id"], "98765")
        self.assertFalse(bot.EXEC_CONFIG_PATH.with_suffix(".json.tmp").exists())

        # Corrupt >5% basis between NQ=F and ^NDX must NOT be grafted
        idx_fut = pd.date_range(
            pd.Timestamp.now(tz="America/New_York").normalize() + pd.Timedelta(hours=9, minutes=30),
            periods=20, freq="5min", tz="America/New_York"
        )
        # Ensure warmup exists so prepare_session_dataframe succeeds cleanly
        warmup = pd.date_range(idx_fut[0] - pd.Timedelta(days=5), periods=100, freq="5min", tz="America/New_York")
        full_fut_idx = warmup.append(idx_fut)
        df_fut = pd.DataFrame({
            "open": 20000.0, "high": 20010.0, "low": 19990.0, "close": 20000.0, "volume": 5000.0
        }, index=full_fut_idx)
        df_cash_bad = pd.DataFrame({
            "open": 10000.0, "high": 10010.0, "low": 9990.0, "close": 10000.0, "volume": 0.0
        }, index=idx_fut.append(pd.date_range(idx_fut[-1] + pd.Timedelta(minutes=5), periods=2, freq="5min", tz="America/New_York")))

        orig_raw = dict(bot.RAW_DF_CACHE)
        orig_hist = dict(bot.HIST_DF_CACHE)
        try:
            bot.RAW_DF_CACHE.clear()
            bot.HIST_DF_CACHE.clear()
            with mock.patch.object(bot, "_dl_yf_bars", side_effect=[df_fut, df_fut.tail(25), df_cash_bad]):
                out = bot._get_symbol_df("NQ=F")
                # Basis was +10,000 (50% of 20k) -> rejected, so latest bar stays at idx_fut[-1]
                self.assertEqual(out.index[-1], idx_fut[-1])
        finally:
            bot.RAW_DF_CACHE.clear()
            bot.RAW_DF_CACHE.update(orig_raw)
            bot.HIST_DF_CACHE.clear()
            bot.HIST_DF_CACHE.update(orig_hist)


if __name__ == "__main__":
    unittest.main(verbosity=2)
