"""Visualization utilities for ICT Unicorn & Turtle Soup backtest comparisons."""

from __future__ import annotations

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.backtester import BacktestResult
from src.config import DEFAULT_TOPSTEP

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

STRATEGY_LABELS = {
    "unicorn_only": "1. Unicorn Only",
    "turtle_soup_only": "2. Turtle Soup Only",
    "combined_confluence": "3A. Combo Confluence (TS -> Unicorn)",
    "combined_portfolio": "3B. Combo Portfolio (TS + Unicorn)",
}

STRATEGY_COLORS = {
    "unicorn_only": "#38bdf8",
    "turtle_soup_only": "#f59e0b",
    "combined_confluence": "#a855f7",
    "combined_portfolio": "#22c55e",
}


def plot_equity_comparison(
    results: dict[tuple[str, str], BacktestResult],
    symbols: list[str],
    strategies: list[str],
    save_path: Path | None = None,
) -> Path:
    """Plot side-by-side equity curves for MNQ, MES, MGC across all strategies."""
    plt.style.use("dark_background")
    fig, axes = plt.subplots(1, len(symbols), figsize=(18, 5.5), sharey=False)
    if len(symbols) == 1:
        axes = [axes]

    for ax, sym in zip(axes, symbols):
        for strat in strategies:
            res = results[(sym, strat)]
            eq = res.equity_curve
            label = f"{STRATEGY_LABELS[strat]} ({res.metrics['net_pnl']:+,.0f}$)"
            ax.plot(
                eq.index,
                eq.values,
                label=label,
                color=STRATEGY_COLORS[strat],
                linewidth=2.0,
            )

        ax.axhline(DEFAULT_TOPSTEP.account_size, color="#94a3b8", linestyle="--", linewidth=0.9, alpha=0.6)
        ax.axhline(
            DEFAULT_TOPSTEP.account_size + DEFAULT_TOPSTEP.profit_target,
            color="#22c55e",
            linestyle=":",
            linewidth=1.1,
            alpha=0.8,
            label="Topstep Target (+$3,000)",
        )
        ax.axhline(
            DEFAULT_TOPSTEP.account_size - DEFAULT_TOPSTEP.max_loss_limit,
            color="#ef4444",
            linestyle=":",
            linewidth=1.1,
            alpha=0.8,
            label="Initial MLL (-$2,000)",
        )
        ax.set_title(f"{sym} — Equity Curve (5m, 60 Days)", fontsize=12, fontweight="bold", pad=10)
        ax.set_ylabel("Account Balance ($)")
        ax.grid(True, alpha=0.18)
        ax.tick_params(axis="x", rotation=30, labelsize=8)
        ax.legend(fontsize=8, loc="best", framealpha=0.35)

    fig.suptitle(
        "ICT Unicorn vs Turtle Soup vs Combined — Topstep 50K Rules (Risk USD 150/trade, PDLL USD 400)",
        fontsize=14,
        fontweight="bold",
        y=1.02,
    )
    plt.tight_layout()
    out = save_path or (OUTPUT_DIR / "equity_comparison.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out


def plot_summary_bars(summary_df: pd.DataFrame, save_path: Path | None = None) -> Path:
    """Plot grouped bar chart of Net PnL and Topstep Monte Carlo Pass Rate."""
    plt.style.use("dark_background")
    symbols = list(summary_df["symbol"].unique())
    strategies = list(summary_df["strategy"].unique())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.2))
    x = np.arange(len(symbols))
    width = 0.19

    for idx, strat in enumerate(strategies):
        sub = summary_df[summary_df["strategy"] == strat].set_index("symbol").reindex(symbols)
        offset = (idx - (len(strategies) - 1) / 2.0) * width
        color = STRATEGY_COLORS[strat]
        label = STRATEGY_LABELS[strat]

        bars1 = ax1.bar(x + offset, sub["net_pnl"], width, label=label, color=color, alpha=0.9)
        bars2 = ax2.bar(x + offset, sub["mc_pass_rate"], width, label=label, color=color, alpha=0.9)

        for b in bars1:
            h = b.get_height()
            ax1.text(
                b.get_x() + b.get_width() / 2,
                h + (40 if h >= 0 else -120),
                f"{h:+.0f}",
                ha="center",
                va="bottom" if h >= 0 else "top",
                fontsize=7.5,
            )
        for b in bars2:
            h = b.get_height()
            ax2.text(
                b.get_x() + b.get_width() / 2,
                h + 1.2,
                f"{h:.0f}%",
                ha="center",
                va="bottom",
                fontsize=7.5,
            )

    ax1.axhline(0, color="#94a3b8", linewidth=0.9)
    ax1.set_xticks(x)
    ax1.set_xticklabels(symbols, fontsize=11, fontweight="bold")
    ax1.set_ylabel("Net PnL ($)")
    ax1.set_title("Net PnL (60 Days, After Fees & Slippage)", fontsize=12, fontweight="bold")
    ax1.grid(True, axis="y", alpha=0.18)
    ax1.legend(fontsize=8, loc="best", framealpha=0.35)

    ax2.set_xticks(x)
    ax2.set_xticklabels(symbols, fontsize=11, fontweight="bold")
    ax2.set_ylabel("Pass Rate (%)")
    ax2.set_ylim(0, 108)
    ax2.set_title("Topstep 50K Combine Pass Rate (1,000 Monte Carlo Runs)", fontsize=12, fontweight="bold")
    ax2.grid(True, axis="y", alpha=0.18)

    plt.tight_layout()
    out = save_path or (OUTPUT_DIR / "topstep_comparison_bars.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out
