"""Causal ICT Trading Strategies:
1. unicorn_only         - ICT Unicorn Model (MSS + Displacement + Breaker Block & FVG overlap)
2. turtle_soup_only     - ICT Turtle Soup (Liquidity Raid & Rejection close back inside range)
3. combined_confluence  - A+ Confluence (Turtle Soup stop-hunt followed by Unicorn retest)
4. combined_portfolio   - Dual-engine portfolio (both Unicorn & Turtle Soup under shared Topstep risk)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np
import pandas as pd

from src.ict_detectors import (
    FVGZone,
    SwingPoint,
    check_confirmed_swing,
    compute_indicators,
    detect_fvg_at,
    find_breaker_block,
)


@dataclass
class TradeSignal:
    strategy: str
    sub_type: str        # "UNICORN", "TURTLE_SOUP", "TS_UNICORN"
    direction: str       # "long" or "short"
    signal_idx: int
    order_type: str      # "limit" or "market"
    entry_price: float
    stop_loss: float
    take_profit: float
    expiry_idx: int
    meta: dict = field(default_factory=dict)


def generate_signals(
    df_raw: pd.DataFrame,
    strategy: str,
    rr_ratio: float = 2.0,
    swing_left: int = 3,
    swing_right: int = 2,
    killzone_only: bool = True,
    max_limit_wait: int = 12,
    ts_to_unicorn_window: int = 18,
) -> tuple[pd.DataFrame, list[TradeSignal]]:
    """Generate strictly causal trading signals for the selected strategy."""
    if strategy not in {
        "unicorn_only",
        "turtle_soup_only",
        "silver_bullet_only",
        "ict_2022_ote_only",
        "combined_confluence",
        "combined_portfolio",
        "champion_combo",
    }:
        raise ValueError(f"Unknown strategy: {strategy}")

    df = compute_indicators(df_raw)
    n = len(df)

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    atrs = df["atr"].to_numpy(dtype=float)
    bodies = df["body"].to_numpy(dtype=float)
    ranges = df["range"].to_numpy(dtype=float)
    eq_50 = df["eq_50"].to_numpy(dtype=float)
    in_kz = df["in_killzone"].to_numpy(dtype=bool)
    in_sb = df["in_silver_bullet"].to_numpy(dtype=bool)
    pdh = df["pdh"].to_numpy(dtype=float)
    pdl = df["pdl"].to_numpy(dtype=float)
    hhmm = df["hhmm"].to_numpy(dtype=int)

    swing_highs: list[SwingPoint] = []
    swing_lows: list[SwingPoint] = []
    recent_fvgs: list[FVGZone] = []

    # Track already-broken swings so each MSS triggers at most once
    broken_sh_pivots: set[int] = set()
    broken_sl_pivots: set[int] = set()

    # Track most recent Turtle Soup events for Confluence mode
    last_ts_long_idx: int = -999
    last_ts_long_low: float = np.nan
    last_ts_short_idx: int = -999
    last_ts_short_high: float = np.nan

    # Track PDH/PDL sweeps per day so they only fire once per day
    dates = df["date_ny"].to_numpy()
    pdh_swept_date = None
    pdl_swept_date = None

    signals: list[TradeSignal] = []

    for i in range(max(swing_left + swing_right + 2, 20), n - 1):
        # 1. Causally register newly confirmed swings at bar i
        sh, sl = check_confirmed_swing(highs, lows, i, left=swing_left, right=swing_right)
        if sh is not None:
            swing_highs.append(sh)
            if len(swing_highs) > 40:
                swing_highs.pop(0)
        if sl is not None:
            swing_lows.append(sl)
            if len(swing_lows) > 40:
                swing_lows.pop(0)

        # 2. Causally detect FVG completing at bar i
        fvg = detect_fvg_at(highs, lows, atrs, i, min_atr_ratio=0.12)
        if fvg is not None:
            recent_fvgs.append(fvg)
            if len(recent_fvgs) > 30:
                recent_fvgs.pop(0)

        # Avoid opening new setups right before EOD flatten (after 15:15 ET)
        if hhmm[i] >= 1515 or hhmm[i] < 100:
            continue

        atr_i = max(atrs[i], 1e-6)
        allowed_time = (not killzone_only) or bool(in_kz[i])

        # =====================================================================
        # A. TURTLE SOUP DETECTION (Sweep of SSL/BSL + Rejection Close Back In)
        # =====================================================================
        ts_signal_bar: TradeSignal | None = None

        # --- Bullish Turtle Soup (Sweeps untaken Swing Low or PDL) ---
        candidate_ssls = [
            s for s in swing_lows
            if (not s.swept) and (i - s.pivot_idx >= 5) and (i - s.pivot_idx <= 120)
        ]
        swept_ssl: float | None = None
        for s in reversed(candidate_ssls):
            if lows[i] < s.price:
                s.swept = True
                s.swept_idx = i
                if closes[i] > s.price:
                    swept_ssl = s.price
                    break

        # Also check PDL raid
        if swept_ssl is None and not np.isnan(pdl[i]) and pdl_swept_date != dates[i]:
            if lows[i] < pdl[i] and closes[i] > pdl[i]:
                swept_ssl = float(pdl[i])
                pdl_swept_date = dates[i]

        if swept_ssl is not None:
            lower_wick = min(opens[i], closes[i]) - lows[i]
            close_pos = (closes[i] - lows[i]) / ranges[i]
            is_rejection = (lower_wick >= 0.28 * ranges[i]) or (
                closes[i] > opens[i] and close_pos >= 0.55
            )
            in_discount = np.isnan(eq_50[i]) or (lows[i] <= eq_50[i])

            if is_rejection and in_discount:
                last_ts_long_idx = i
                last_ts_long_low = float(lows[i])

                if allowed_time and strategy in {"turtle_soup_only", "combined_portfolio", "champion_combo"}:
                    entry = float(closes[i])
                    stop = float(lows[i] - 0.15 * atr_i)
                    risk = entry - stop
                    if risk >= 0.35 * atr_i and risk <= 3.0 * atr_i:
                        ts_signal_bar = TradeSignal(
                            strategy=strategy,
                            sub_type="TURTLE_SOUP",
                            direction="long",
                            signal_idx=i,
                            order_type="market",
                            entry_price=entry,
                            stop_loss=stop,
                            take_profit=entry + rr_ratio * risk,
                            expiry_idx=i + 1,
                            meta={"sweep_level": swept_ssl, "sweep_low": float(lows[i])},
                        )

        # --- Bearish Turtle Soup (Sweeps untaken Swing High or PDH) ---
        candidate_bsls = [
            s for s in swing_highs
            if (not s.swept) and (i - s.pivot_idx >= 5) and (i - s.pivot_idx <= 120)
        ]
        swept_bsl: float | None = None
        for s in reversed(candidate_bsls):
            if highs[i] > s.price:
                s.swept = True
                s.swept_idx = i
                if closes[i] < s.price:
                    swept_bsl = s.price
                    break

        if swept_bsl is None and not np.isnan(pdh[i]) and pdh_swept_date != dates[i]:
            if highs[i] > pdh[i] and closes[i] < pdh[i]:
                swept_bsl = float(pdh[i])
                pdh_swept_date = dates[i]

        if swept_bsl is not None:
            upper_wick = highs[i] - max(opens[i], closes[i])
            close_pos = (highs[i] - closes[i]) / ranges[i]
            is_rejection = (upper_wick >= 0.28 * ranges[i]) or (
                closes[i] < opens[i] and close_pos >= 0.55
            )
            in_premium = np.isnan(eq_50[i]) or (highs[i] >= eq_50[i])

            if is_rejection and in_premium:
                last_ts_short_idx = i
                last_ts_short_high = float(highs[i])

                if allowed_time and ts_signal_bar is None and strategy in {"turtle_soup_only", "combined_portfolio", "champion_combo"}:
                    entry = float(closes[i])
                    stop = float(highs[i] + 0.15 * atr_i)
                    risk = stop - entry
                    if risk >= 0.35 * atr_i and risk <= 3.0 * atr_i:
                        ts_signal_bar = TradeSignal(
                            strategy=strategy,
                            sub_type="TURTLE_SOUP",
                            direction="short",
                            signal_idx=i,
                            order_type="market",
                            entry_price=entry,
                            stop_loss=stop,
                            take_profit=entry - rr_ratio * risk,
                            expiry_idx=i + 1,
                            meta={"sweep_level": swept_bsl, "sweep_high": float(highs[i])},
                        )

        # =====================================================================
        # B. ICT UNICORN DETECTION (MSS + Displacement + Breaker Block ∩ FVG)
        # =====================================================================
        unicorn_signal_bar: TradeSignal | None = None

        if allowed_time and strategy in {"unicorn_only", "combined_confluence", "combined_portfolio", "champion_combo"}:
            # --- Bullish Unicorn ---
            # Check if bar i displaces and closes above a recent unbroken Swing High
            unbroken_shs = [
                s for s in swing_highs
                if (s.pivot_idx not in broken_sh_pivots) and (i - s.pivot_idx <= 45)
            ]
            if unbroken_shs and closes[i] > opens[i]:
                target_sh = unbroken_shs[-1]
                # Require displacement break above target_sh
                displacement_ok = (
                    closes[i] > target_sh.price
                    and closes[i - 1] <= target_sh.price
                    and (bodies[i] >= 0.45 * atr_i or (closes[i] - opens[max(0, i - 1)]) >= 0.9 * atr_i)
                )
                if displacement_ok:
                    broken_sh_pivots.add(target_sh.pivot_idx)
                    bb = find_breaker_block(opens, highs, lows, closes, "bullish", target_sh.pivot_idx, i)

                    # Find bullish FVGs created in this displacement leg (last 4 bars up to i)
                    matching_fvgs = [
                        g for g in reversed(recent_fvgs)
                        if g.direction == "bullish" and (i - 4 <= g.created_idx <= i)
                    ]
                    for g in matching_fvgs:
                        ov_low = max(bb.low, g.low)
                        ov_high = min(bb.high, g.high)
                        if ov_high > ov_low:
                            # Valid Unicorn Overlap found!
                            has_recent_ts = (i - last_ts_long_idx) <= ts_to_unicorn_window

                            if strategy == "combined_confluence" and not has_recent_ts:
                                continue

                            # Entry at top of Unicorn overlap zone (front-run limit)
                            entry = float(ov_high)
                            if entry >= closes[i]:
                                entry = float((ov_low + ov_high) / 2.0)

                            zone_bottom = min(bb.low, g.low)
                            stop = float(zone_bottom - 0.25 * atr_i)
                            if has_recent_ts and not np.isnan(last_ts_long_low):
                                # Tighten/anchor near TS low if reasonable
                                alt_stop = float(last_ts_long_low - 0.15 * atr_i)
                                if (entry - alt_stop) <= 2.5 * atr_i and alt_stop < entry:
                                    stop = min(stop, alt_stop)

                            risk = entry - stop
                            if risk >= 0.40 * atr_i and risk <= 3.2 * atr_i and entry < closes[i]:
                                unicorn_signal_bar = TradeSignal(
                                    strategy=strategy,
                                    sub_type="TS_UNICORN" if has_recent_ts else "UNICORN",
                                    direction="long",
                                    signal_idx=i,
                                    order_type="limit",
                                    entry_price=entry,
                                    stop_loss=stop,
                                    take_profit=entry + rr_ratio * risk,
                                    expiry_idx=min(n - 1, i + max_limit_wait),
                                    meta={
                                        "bb_low": bb.low,
                                        "bb_high": bb.high,
                                        "bb_idx": bb.candle_idx,
                                        "fvg_low": g.low,
                                        "fvg_high": g.high,
                                        "fvg_idx": g.created_idx,
                                        "ov_low": ov_low,
                                        "ov_high": ov_high,
                                        "mss_level": target_sh.price,
                                        "has_ts": has_recent_ts,
                                    },
                                )
                                break

            # --- Bearish Unicorn ---
            if unicorn_signal_bar is None:
                unbroken_sls = [
                    s for s in swing_lows
                    if (s.pivot_idx not in broken_sl_pivots) and (i - s.pivot_idx <= 45)
                ]
                if unbroken_sls and closes[i] < opens[i]:
                    target_sl = unbroken_sls[-1]
                    displacement_ok = (
                        closes[i] < target_sl.price
                        and closes[i - 1] >= target_sl.price
                        and (bodies[i] >= 0.45 * atr_i or (opens[max(0, i - 1)] - closes[i]) >= 0.9 * atr_i)
                    )
                    if displacement_ok:
                        broken_sl_pivots.add(target_sl.pivot_idx)
                        bb = find_breaker_block(opens, highs, lows, closes, "bearish", target_sl.pivot_idx, i)

                        matching_fvgs = [
                            g for g in reversed(recent_fvgs)
                            if g.direction == "bearish" and (i - 4 <= g.created_idx <= i)
                        ]
                        for g in matching_fvgs:
                            ov_low = max(bb.low, g.low)
                            ov_high = min(bb.high, g.high)
                            if ov_high > ov_low:
                                has_recent_ts = (i - last_ts_short_idx) <= ts_to_unicorn_window

                                if strategy == "combined_confluence" and not has_recent_ts:
                                    continue

                                entry = float(ov_low)
                                if entry <= closes[i]:
                                    entry = float((ov_low + ov_high) / 2.0)

                                zone_top = max(bb.high, g.high)
                                stop = float(zone_top + 0.25 * atr_i)
                                if has_recent_ts and not np.isnan(last_ts_short_high):
                                    alt_stop = float(last_ts_short_high + 0.15 * atr_i)
                                    if (alt_stop - entry) <= 2.5 * atr_i and alt_stop > entry:
                                        stop = max(stop, alt_stop)

                                risk = stop - entry
                                if risk >= 0.40 * atr_i and risk <= 3.2 * atr_i and entry > closes[i]:
                                    unicorn_signal_bar = TradeSignal(
                                        strategy=strategy,
                                        sub_type="TS_UNICORN" if has_recent_ts else "UNICORN",
                                        direction="short",
                                        signal_idx=i,
                                        order_type="limit",
                                        entry_price=entry,
                                        stop_loss=stop,
                                        take_profit=entry - rr_ratio * risk,
                                        expiry_idx=min(n - 1, i + max_limit_wait),
                                        meta={
                                            "bb_low": bb.low,
                                            "bb_high": bb.high,
                                            "bb_idx": bb.candle_idx,
                                            "fvg_low": g.low,
                                            "fvg_high": g.high,
                                            "fvg_idx": g.created_idx,
                                            "ov_low": ov_low,
                                            "ov_high": ov_high,
                                            "mss_level": target_sl.price,
                                            "has_ts": has_recent_ts,
                                        },
                                    )
                                    break

        # =====================================================================
        # C. ICT SILVER BULLET (03-04, 10-11, 14-15 NY: Recent Sweep/Structure + First FVG)
        # =====================================================================
        sb_signal_bar: TradeSignal | None = None
        if bool(in_sb[i]) and fvg is not None and strategy in {"silver_bullet_only", "champion_combo"}:
            if fvg.direction == "bullish" and closes[i] > opens[i]:
                # Require recent structure shift or liquidity sweep in discount/momentum
                recent_low = float(np.min(lows[max(0, i - 6) : i + 1]))
                if (not np.isnan(eq_50[i]) and recent_low <= eq_50[i]) or (i - last_ts_long_idx <= 12):
                    entry = float(fvg.high)
                    if entry >= closes[i]:
                        entry = float((fvg.low + fvg.high) / 2.0)
                    stop = float(min(recent_low, fvg.low) - 0.20 * atr_i)
                    risk = entry - stop
                    if 0.40 * atr_i <= risk <= 2.8 * atr_i and entry < closes[i]:
                        sb_signal_bar = TradeSignal(
                            strategy=strategy,
                            sub_type="SILVER_BULLET",
                            direction="long",
                            signal_idx=i,
                            order_type="limit",
                            entry_price=entry,
                            stop_loss=stop,
                            take_profit=entry + rr_ratio * risk,
                            expiry_idx=min(n - 1, i + 10),
                            meta={"fvg_low": fvg.low, "fvg_high": fvg.high, "fvg_idx": i},
                        )
            elif fvg.direction == "bearish" and closes[i] < opens[i]:
                recent_high = float(np.max(highs[max(0, i - 6) : i + 1]))
                if (not np.isnan(eq_50[i]) and recent_high >= eq_50[i]) or (i - last_ts_short_idx <= 12):
                    entry = float(fvg.low)
                    if entry <= closes[i]:
                        entry = float((fvg.low + fvg.high) / 2.0)
                    stop = float(max(recent_high, fvg.high) + 0.20 * atr_i)
                    risk = stop - entry
                    if 0.40 * atr_i <= risk <= 2.8 * atr_i and entry > closes[i]:
                        sb_signal_bar = TradeSignal(
                            strategy=strategy,
                            sub_type="SILVER_BULLET",
                            direction="short",
                            signal_idx=i,
                            order_type="limit",
                            entry_price=entry,
                            stop_loss=stop,
                            take_profit=entry - rr_ratio * risk,
                            expiry_idx=min(n - 1, i + 10),
                            meta={"fvg_low": fvg.low, "fvg_high": fvg.high, "fvg_idx": i},
                        )

        # =====================================================================
        # D. ICT 2022 MENTORSHIP OTE MODEL (MSS + FVG + Fib 62%–79% Retracement)
        # =====================================================================
        ote_signal_bar: TradeSignal | None = None
        if allowed_time and fvg is not None and strategy == "ict_2022_ote_only":
            if fvg.direction == "bullish" and swing_highs and swing_lows:
                last_sh = swing_highs[-1]
                leg_low = float(np.min(lows[max(0, i - 10) : i + 1]))
                leg_high = float(closes[i])
                leg_range = leg_high - leg_low
                if closes[i] > last_sh.price and leg_range >= 1.2 * atr_i:
                    ote_62 = leg_high - 0.62 * leg_range
                    ote_79 = leg_high - 0.79 * leg_range
                    # Require FVG near OTE zone
                    if fvg.low <= ote_62 and fvg.high >= ote_79:
                        entry = float(ote_62)
                        stop = float(leg_low - 0.15 * atr_i)
                        risk = entry - stop
                        if 0.40 * atr_i <= risk <= 2.8 * atr_i and entry < closes[i]:
                            ote_signal_bar = TradeSignal(
                                strategy=strategy,
                                sub_type="ICT_2022_OTE",
                                direction="long",
                                signal_idx=i,
                                order_type="limit",
                                entry_price=entry,
                                stop_loss=stop,
                                take_profit=entry + rr_ratio * risk,
                                expiry_idx=min(n - 1, i + max_limit_wait),
                                meta={"ote_62": ote_62, "ote_79": ote_79, "fvg_low": fvg.low, "fvg_high": fvg.high},
                            )
            elif fvg.direction == "bearish" and swing_highs and swing_lows:
                last_sl = swing_lows[-1]
                leg_high = float(np.max(highs[max(0, i - 10) : i + 1]))
                leg_low = float(closes[i])
                leg_range = leg_high - leg_low
                if closes[i] < last_sl.price and leg_range >= 1.2 * atr_i:
                    ote_62 = leg_low + 0.62 * leg_range
                    ote_79 = leg_low + 0.79 * leg_range
                    if fvg.high >= ote_62 and fvg.low <= ote_79:
                        entry = float(ote_62)
                        stop = float(leg_high + 0.15 * atr_i)
                        risk = stop - entry
                        if 0.40 * atr_i <= risk <= 2.8 * atr_i and entry > closes[i]:
                            ote_signal_bar = TradeSignal(
                                strategy=strategy,
                                sub_type="ICT_2022_OTE",
                                direction="short",
                                signal_idx=i,
                                order_type="limit",
                                entry_price=entry,
                                stop_loss=stop,
                                take_profit=entry - rr_ratio * risk,
                                expiry_idx=min(n - 1, i + max_limit_wait),
                                meta={"ote_62": ote_62, "ote_79": ote_79, "fvg_low": fvg.low, "fvg_high": fvg.high},
                            )

        # Emit signal(s) in priority order
        if unicorn_signal_bar is not None:
            signals.append(unicorn_signal_bar)
        elif ts_signal_bar is not None:
            signals.append(ts_signal_bar)
        elif sb_signal_bar is not None:
            signals.append(sb_signal_bar)
        elif ote_signal_bar is not None:
            signals.append(ote_signal_bar)

    return df, signals
