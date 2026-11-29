"""Realistic bar-by-bar Futures backtester tailored for Topstep 50K rules.

Key realism safeguards:
- Zero look-ahead bias (signals fire on bar i close; fills checked starting bar i+1).
- Pessimistic intrabar resolution: if both SL and TP touch on the same bar, SL fills first.
- Includes round-turn commission + slippage ticks per side.
- Topstep intraday controls: Personal Daily Loss Limit (PDLL), Daily Profit Cap (Consistency),
  Max Trades/Day, Max Micro Contracts, and mandatory EOD flatten before market close.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import numpy as np
import pandas as pd

from src.config import DEFAULT_TOPSTEP, InstrumentSpec, Topstep50KConfig
from src.strategies import TradeSignal


@dataclass
class ExecutedTrade:
    symbol: str
    strategy: str
    sub_type: str
    direction: str
    signal_time: pd.Timestamp
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    entry_idx: int
    exit_idx: int
    entry_price: float
    exit_price: float
    stop_loss: float
    take_profit: float
    contracts: int
    gross_pnl: float
    costs: float
    net_pnl: float
    r_multiple: float
    exit_reason: str     # "TP", "SL", "EOD"
    meta: dict = field(default_factory=dict)


@dataclass
class BacktestResult:
    symbol: str
    strategy: str
    trades: list[ExecutedTrade]
    daily_pnl: pd.Series
    equity_curve: pd.Series
    metrics: dict


def _calc_contracts(
    sl_points: float,
    spec: InstrumentSpec,
    cfg: Topstep50KConfig,
) -> int:
    """Size Micro Futures contracts to fit Topstep newbie risk budget."""
    slip_pts_rt = 2.0 * spec.slippage_ticks * spec.tick_size
    risk_per_contract = (sl_points + slip_pts_rt) * spec.point_value + spec.commission_rt
    if risk_per_contract <= 0:
        return 0
    if risk_per_contract > cfg.risk_per_trade * cfg.max_risk_multiplier:
        # Stop is too wide even for 1 Micro contract -> skip trade to protect MLL
        return 0
    qty = max(1, int(math.floor(cfg.risk_per_trade / risk_per_contract)))
    return min(qty, cfg.max_contracts)


def run_backtest(
    df: pd.DataFrame,
    signals: list[TradeSignal],
    spec: InstrumentSpec,
    strategy_name: str,
    cfg: Topstep50KConfig = DEFAULT_TOPSTEP,
) -> BacktestResult:
    """Simulate execution of TradeSignals with Topstep daily guardrails."""
    n = len(df)
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    times = df.index
    dates = df["date_ny"].to_numpy()
    hhmm = df["hhmm"].to_numpy(dtype=int)

    eod_hhmm = cfg.eod_flatten_hour * 100 + cfg.eod_flatten_minute
    slip_pts = spec.slippage_ticks * spec.tick_size

    # Map signal_idx -> list of signals
    sig_map: dict[int, list[TradeSignal]] = {}
    for s in signals:
        sig_map.setdefault(s.signal_idx, []).append(s)

    pending: TradeSignal | None = None
    open_pos: dict | None = None

    trades: list[ExecutedTrade] = []
    daily_pnl_map: dict = {}
    daily_trades_count: dict = {}

    for i in range(n):
        day = dates[i]
        day_pnl = daily_pnl_map.get(day, 0.0)
        day_cnt = daily_trades_count.get(day, 0)

        # 1. Manage existing open position on bar i
        if open_pos is not None:
            direction = open_pos["direction"]
            sl = open_pos["sl"]
            tp = open_pos["tp"]
            exit_price: float | None = None
            exit_reason = ""

            # Mandatory EOD flatten check
            if hhmm[i] >= eod_hhmm:
                exit_price = closes[i] - slip_pts if direction == "long" else closes[i] + slip_pts
                exit_reason = "EOD"
            elif direction == "long":
                # Pessimistic priority: SL checked before TP on the same bar
                if lows[i] <= sl:
                    exit_price = min(opens[i], sl) - slip_pts
                    exit_reason = "SL"
                elif highs[i] >= tp:
                    exit_price = max(opens[i], tp)  # Limit TP fill
                    exit_reason = "TP"
            else:
                if highs[i] >= sl:
                    exit_price = max(opens[i], sl) + slip_pts
                    exit_reason = "SL"
                elif lows[i] <= tp:
                    exit_price = min(opens[i], tp)  # Limit TP fill
                    exit_reason = "TP"

            if exit_price is not None:
                qty = open_pos["contracts"]
                ent = open_pos["entry_price"]
                pts = (exit_price - ent) if direction == "long" else (ent - exit_price)
                gross = pts * spec.point_value * qty
                costs = spec.commission_rt * qty
                net = gross - costs
                init_risk_usd = open_pos["init_risk_usd"]
                r_mult = net / init_risk_usd if init_risk_usd > 0 else 0.0

                trades.append(
                    ExecutedTrade(
                        symbol=spec.symbol,
                        strategy=strategy_name,
                        sub_type=open_pos["sub_type"],
                        direction=direction,
                        signal_time=times[open_pos["signal_idx"]],
                        entry_time=times[open_pos["entry_idx"]],
                        exit_time=times[i],
                        entry_idx=open_pos["entry_idx"],
                        exit_idx=i,
                        entry_price=ent,
                        exit_price=float(exit_price),
                        stop_loss=sl,
                        take_profit=tp,
                        contracts=qty,
                        gross_pnl=float(gross),
                        costs=float(costs),
                        net_pnl=float(net),
                        r_multiple=float(r_mult),
                        exit_reason=exit_reason,
                        meta=open_pos["meta"],
                    )
                )
                daily_pnl_map[day] = daily_pnl_map.get(day, 0.0) + net
                day_pnl = daily_pnl_map[day]
                open_pos = None

        # 2. Check pending order fills on bar i (if flat & daily guardrails allow)
        day_locked = (
            day_pnl <= -cfg.personal_daily_loss_limit
            or day_pnl >= cfg.daily_profit_cap
            or day_cnt >= cfg.max_trades_per_day
            or hhmm[i] >= eod_hhmm - 15
        )
        if day_locked:
            pending = None

        if open_pos is None and pending is not None and not day_locked:
            if i > pending.expiry_idx:
                pending = None
            else:
                filled_price: float | None = None
                if pending.order_type == "market":
                    # Execute on next bar open + slippage
                    filled_price = (
                        opens[i] + slip_pts if pending.direction == "long" else opens[i] - slip_pts
                    )
                else:
                    # Limit order fill check
                    if pending.direction == "long" and lows[i] <= pending.entry_price:
                        filled_price = min(opens[i], pending.entry_price)
                    elif pending.direction == "short" and highs[i] >= pending.entry_price:
                        filled_price = max(opens[i], pending.entry_price)

                if filled_price is not None:
                    sl_dist = (
                        filled_price - pending.stop_loss
                        if pending.direction == "long"
                        else pending.stop_loss - filled_price
                    )
                    if sl_dist > 0:
                        qty = _calc_contracts(sl_dist, spec, cfg)
                        if qty > 0:
                            # Recalculate TP cleanly from actual filled price using original RR
                            orig_risk = abs(pending.entry_price - pending.stop_loss)
                            orig_rr = (
                                abs(pending.take_profit - pending.entry_price) / orig_risk
                                if orig_risk > 0
                                else 2.0
                            )
                            tp_adj = (
                                filled_price + orig_rr * sl_dist
                                if pending.direction == "long"
                                else filled_price - orig_rr * sl_dist
                            )
                            init_risk_usd = sl_dist * spec.point_value * qty + spec.commission_rt * qty
                            open_pos = {
                                "direction": pending.direction,
                                "sub_type": pending.sub_type,
                                "signal_idx": pending.signal_idx,
                                "entry_idx": i,
                                "entry_price": float(filled_price),
                                "sl": float(pending.stop_loss),
                                "tp": float(tp_adj),
                                "contracts": qty,
                                "init_risk_usd": float(init_risk_usd),
                                "meta": pending.meta,
                            }
                            daily_trades_count[day] = daily_trades_count.get(day, 0) + 1
                            day_cnt = daily_trades_count[day]
                    pending = None

        # 3. Register new signals generated at the close of bar i (to be filled >= bar i+1)
        if open_pos is None and not day_locked and i in sig_map:
            pending = sig_map[i][0]

    # Build daily PnL series & equity curve across all trading dates in df
    all_dates = sorted(set(dates))
    daily_series = pd.Series(
        [daily_pnl_map.get(d, 0.0) for d in all_dates],
        index=pd.to_datetime(all_dates),
        name=f"{spec.symbol}_{strategy_name}",
    )
    equity_curve = cfg.account_size + daily_series.cumsum()

    metrics = compute_metrics(trades, daily_series, equity_curve, cfg)
    return BacktestResult(
        symbol=spec.symbol,
        strategy=strategy_name,
        trades=trades,
        daily_pnl=daily_series,
        equity_curve=equity_curve,
        metrics=metrics,
    )


def compute_metrics(
    trades: list[ExecutedTrade],
    daily_pnl: pd.Series,
    equity_curve: pd.Series,
    cfg: Topstep50KConfig,
) -> dict:
    """Compute core performance & risk metrics."""
    total_trades = len(trades)
    if total_trades == 0:
        return {
            "trades": 0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "net_pnl": 0.0,
            "avg_r": 0.0,
            "max_dd_usd": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "best_day": 0.0,
            "worst_day": 0.0,
            "active_days": 0,
        }

    pnls = np.array([t.net_pnl for t in trades], dtype=float)
    rs = np.array([t.r_multiple for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]

    gross_profit = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
    pf = gross_profit / gross_loss if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)

    # EOD Peak-to-trough Max Drawdown in USD
    running_peak = np.maximum.accumulate(
        np.concatenate([[cfg.account_size], equity_curve.to_numpy(dtype=float)])
    )[1:]
    drawdowns = running_peak - equity_curve.to_numpy(dtype=float)
    max_dd = float(np.max(drawdowns)) if len(drawdowns) else 0.0

    active_days = int((daily_pnl != 0.0).sum())

    return {
        "trades": total_trades,
        "win_rate": float(len(wins) / total_trades * 100.0),
        "profit_factor": float(pf),
        "net_pnl": float(pnls.sum()),
        "avg_r": float(rs.mean()),
        "max_dd_usd": max_dd,
        "avg_win": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss": float(losses.mean()) if len(losses) else 0.0,
        "best_day": float(daily_pnl.max()) if len(daily_pnl) else 0.0,
        "worst_day": float(daily_pnl.min()) if len(daily_pnl) else 0.0,
        "active_days": active_days,
    }
