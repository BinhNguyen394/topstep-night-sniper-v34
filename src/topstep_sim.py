"""Topstep 50K Combine Prop Firm Challenge Simulator (Historical + Monte Carlo).

Models exact core Topstep 50K Combine rules:
- Starting balance: $50,000
- Profit Target: +$3,000 ($53,000)
- EOD Trailing Max Loss Limit (MLL): $2,000 below highest End-of-Day balance (capped at $50,000 once balance >= $52,000)
- Consistency Rule (50%): Best single trading day <= 50% of total profit required to pass
  (if best_day > 0.50 * target, required profit increases to best_day / 0.50).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import DEFAULT_TOPSTEP, Topstep50KConfig


def simulate_single_combine(
    daily_pnls: np.ndarray,
    cfg: Topstep50KConfig = DEFAULT_TOPSTEP,
    max_days: int = 90,
) -> tuple[str, int, float]:
    """Simulate one Topstep 50K Combine attempt from a sequence of daily PnLs.

    Returns: (outcome: 'PASS' | 'FAIL' | 'TIMEOUT', days_taken, final_profit)
    """
    balance = cfg.account_size
    high_watermark = cfg.account_size
    mll_floor = cfg.account_size - cfg.max_loss_limit
    best_day = 0.0

    for day_idx, pnl in enumerate(daily_pnls[:max_days], start=1):
        balance += float(pnl)
        if pnl > best_day:
            best_day = float(pnl)

        # Check EOD MLL breach
        if balance <= mll_floor:
            return "FAIL", day_idx, balance - cfg.account_size

        # Update EOD trailing MLL floor (locks at starting balance $50,000 once HWM >= $52,000)
        if balance > high_watermark:
            high_watermark = balance
            mll_floor = min(cfg.account_size, high_watermark - cfg.max_loss_limit)

        # Check Profit Target + 50% Consistency Rule
        total_profit = balance - cfg.account_size
        required_profit = max(cfg.profit_target, best_day / cfg.consistency_ratio) if best_day > 0 else cfg.profit_target
        if total_profit >= required_profit and total_profit >= cfg.profit_target:
            return "PASS", day_idx, total_profit

    return "TIMEOUT", min(len(daily_pnls), max_days), balance - cfg.account_size


def run_topstep_monte_carlo(
    daily_pnl: pd.Series,
    cfg: Topstep50KConfig = DEFAULT_TOPSTEP,
    n_sims: int = 1000,
    max_days: int = 60,
    seed: int = 42,
) -> dict:
    """Run historical check + bootstrap Monte Carlo simulation of Topstep 50K Combine."""
    active_days = daily_pnl[daily_pnl != 0.0].to_numpy(dtype=float)

    if len(active_days) < 5:
        return {
            "hist_outcome": "N/A",
            "hist_days": 0,
            "mc_pass_rate": 0.0,
            "mc_fail_rate": 0.0,
            "mc_timeout_rate": 100.0,
            "median_pass_days": 0.0,
        }

    # 1. Exact historical chronological sequence
    hist_outcome, hist_days, _ = simulate_single_combine(active_days, cfg=cfg, max_days=len(active_days))

    # 2. Bootstrap Monte Carlo (resample trading days with replacement)
    rng = np.random.default_rng(seed)
    passes = 0
    fails = 0
    pass_days: list[int] = []

    for _ in range(n_sims):
        sampled = rng.choice(active_days, size=max_days, replace=True)
        outcome, days_taken, _ = simulate_single_combine(sampled, cfg=cfg, max_days=max_days)
        if outcome == "PASS":
            passes += 1
            pass_days.append(days_taken)
        elif outcome == "FAIL":
            fails += 1

    return {
        "hist_outcome": hist_outcome,
        "hist_days": hist_days,
        "mc_pass_rate": passes / n_sims * 100.0,
        "mc_fail_rate": fails / n_sims * 100.0,
        "mc_timeout_rate": (n_sims - passes - fails) / n_sims * 100.0,
        "median_pass_days": float(np.median(pass_days)) if pass_days else 0.0,
    }
