"""Causal (zero-lookahead) ICT market structure & liquidity detectors."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class SwingPoint:
    kind: str            # "high" (BSL) or "low" (SSL)
    price: float
    pivot_idx: int       # Bar where the extreme occurred
    confirmed_idx: int   # Bar where pivot was causally confirmed (pivot_idx + right)
    swept: bool = False
    swept_idx: int = -1


@dataclass
class FVGZone:
    direction: str       # "bullish" or "bearish"
    low: float
    high: float
    created_idx: int     # Bar i (3rd candle close)
    size: float


@dataclass
class BreakerBlock:
    direction: str       # "bullish" (broken bearish/up-close OB) or "bearish"
    low: float
    high: float
    candle_idx: int
    broken_idx: int


def compute_indicators(df: pd.DataFrame, atr_len: int = 14) -> pd.DataFrame:
    """Add causal ATR, candle metrics, HTF bias proxy (EMA50), and ICT session flags."""
    out = df.copy()
    high = out["high"]
    low = out["low"]
    close = out["close"]
    open_ = out["open"]

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr"] = tr.rolling(atr_len, min_periods=1).mean()
    out["body"] = (close - open_).abs()
    out["range"] = (high - low).replace(0, np.nan).fillna(1e-9)
    out["is_bull"] = close > open_
    out["is_bear"] = close < open_

    # Higher-timeframe directional context (strictly causal rolling EMA on 5m ~ 4h trend)
    out["ema_fast"] = close.ewm(span=20, adjust=False).mean()
    out["ema_slow"] = close.ewm(span=60, adjust=False).mean()

    # Dealing range (rolling 48 bars = 4 hours on 5m) for Premium/Discount filter
    roll_high = high.rolling(48, min_periods=10).max()
    roll_low = low.rolling(48, min_periods=10).min()
    out["eq_50"] = (roll_high + roll_low) / 2.0

    # Time in America/New_York
    idx_ny = out.index
    hhmm = idx_ny.hour * 100 + idx_ny.minute
    out["hhmm"] = hhmm
    out["date_ny"] = idx_ny.date

    # ICT Killzones (America/New_York):
    # - London Open: 02:00 - 05:00 ET
    # - NY AM Open (Prime for NQ/ES/GC): 08:30 - 11:30 ET
    # - NY PM Silver Bullet: 13:30 - 15:00 ET
    out["in_london_kz"] = (hhmm >= 200) & (hhmm <= 500)
    out["in_ny_am_kz"] = (hhmm >= 830) & (hhmm <= 1130)
    out["in_ny_pm_kz"] = (hhmm >= 1330) & (hhmm <= 1500)
    out["in_killzone"] = out["in_ny_am_kz"] | out["in_ny_pm_kz"] | out["in_london_kz"]

    # ICT Silver Bullet exact 1-hour windows (America/New_York):
    # - London SB: 03:00 - 04:00 ET
    # - NY AM SB : 10:00 - 11:00 ET
    # - NY PM SB : 14:00 - 15:00 ET
    out["in_silver_bullet"] = (
        ((hhmm >= 300) & (hhmm <= 400))
        | ((hhmm >= 1000) & (hhmm <= 1100))
        | ((hhmm >= 1400) & (hhmm <= 1500))
    )

    # Previous Day High / Low (strictly causal: shifted by 1 trading day)
    daily = out.groupby("date_ny").agg(day_high=("high", "max"), day_low=("low", "min"))
    daily["pdh"] = daily["day_high"].shift(1)
    daily["pdl"] = daily["day_low"].shift(1)
    out["pdh"] = out["date_ny"].map(daily["pdh"])
    out["pdl"] = out["date_ny"].map(daily["pdl"])

    return out


def check_confirmed_swing(
    highs: np.ndarray,
    lows: np.ndarray,
    current_idx: int,
    left: int = 3,
    right: int = 2,
) -> tuple[SwingPoint | None, SwingPoint | None]:
    """Causally check at bar `current_idx` if bar `p = current_idx - right` is a swing high/low."""
    p = current_idx - right
    if p < left:
        return None, None

    window_high = highs[p - left : p + right + 1]
    window_low = lows[p - left : p + right + 1]

    sh = None
    sl = None

    if highs[p] == np.max(window_high) and np.sum(window_high == highs[p]) == 1:
        sh = SwingPoint(kind="high", price=float(highs[p]), pivot_idx=p, confirmed_idx=current_idx)
    if lows[p] == np.min(window_low) and np.sum(window_low == lows[p]) == 1:
        sl = SwingPoint(kind="low", price=float(lows[p]), pivot_idx=p, confirmed_idx=current_idx)

    return sh, sl


def detect_fvg_at(
    highs: np.ndarray,
    lows: np.ndarray,
    atrs: np.ndarray,
    idx: int,
    min_atr_ratio: float = 0.15,
) -> FVGZone | None:
    """Causally detect a 3-candle Fair Value Gap completing at bar `idx`."""
    if idx < 2:
        return None

    atr = max(float(atrs[idx - 1]), 1e-9)

    # Bullish FVG: bar[i].low > bar[i-2].high
    if lows[idx] > highs[idx - 2]:
        size = float(lows[idx] - highs[idx - 2])
        if size >= min_atr_ratio * atr:
            return FVGZone(
                direction="bullish",
                low=float(highs[idx - 2]),
                high=float(lows[idx]),
                created_idx=idx,
                size=size,
            )

    # Bearish FVG: bar[i].high < bar[i-2].low
    if highs[idx] < lows[idx - 2]:
        size = float(lows[idx - 2] - highs[idx])
        if size >= min_atr_ratio * atr:
            return FVGZone(
                direction="bearish",
                low=float(highs[idx]),
                high=float(lows[idx - 2]),
                created_idx=idx,
                size=size,
            )

    return None


def find_breaker_block(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    direction: str,
    swing_pivot_idx: int,
    broken_idx: int,
) -> BreakerBlock:
    """Identify the ICT Breaker Block around the broken intermediate swing pivot.

    - Bullish Breaker Block: last up-close (bullish) candle at/near the broken swing high
      (this was a bearish OB that failed when price displaced above it).
    - Bearish Breaker Block: last down-close (bearish) candle at/near the broken swing low.
    """
    start = max(0, swing_pivot_idx - 2)
    end = min(len(closes) - 1, swing_pivot_idx + 2)

    chosen_idx = swing_pivot_idx
    if direction == "bullish":
        # Look for up-close candle near the swing high
        for k in range(end, start - 1, -1):
            if closes[k] > opens[k]:
                chosen_idx = k
                break
        return BreakerBlock(
            direction="bullish",
            low=float(min(opens[chosen_idx], lows[chosen_idx])),
            high=float(highs[chosen_idx]),
            candle_idx=chosen_idx,
            broken_idx=broken_idx,
        )
    else:
        # Look for down-close candle near the swing low
        for k in range(end, start - 1, -1):
            if closes[k] < opens[k]:
                chosen_idx = k
                break
        return BreakerBlock(
            direction="bearish",
            low=float(lows[chosen_idx]),
            high=float(max(opens[chosen_idx], highs[chosen_idx])),
            candle_idx=chosen_idx,
            broken_idx=broken_idx,
        )
