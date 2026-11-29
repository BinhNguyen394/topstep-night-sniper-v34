"""Trade Anatomy Visualizer: Generates zoomed-in candlestick charts for individual ICT trades.

Highlights:
- Real OHLC candlesticks (TradingView dark theme)
- Breaker Block (BB) zone, Fair Value Gap (FVG) zone, and Unicorn Overlap (BB ∩ FVG)
- Market Structure Shift (MSS) broken swing line
- Turtle Soup Liquidity Sweep level (SSL / BSL / PDH / PDL) & stop-hunt rejection wick
- Entry fill marker, Stop Loss line, Take Profit line, Exit marker, Reward/Risk boxes, and PnL badge
"""

from __future__ import annotations

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
import numpy as np
import pandas as pd

from src.backtester import ExecutedTrade
from src.visualizer import OUTPUT_DIR

ANATOMY_DIR = OUTPUT_DIR / "trade_anatomy"
ANATOMY_DIR.mkdir(parents=True, exist_ok=True)


def plot_single_trade_anatomy(
    df: pd.DataFrame,
    trade: ExecutedTrade,
    chart_id: str,
    pad_before: int = 28,
    pad_after: int = 10,
    save_dir: Path = ANATOMY_DIR,
) -> Path:
    """Render an annotated candlestick anatomy chart for a single ExecutedTrade."""
    plt.style.use("dark_background")

    meta = trade.meta or {}
    earliest_feature_idx = min(
        [
            trade.entry_idx,
            meta.get("bb_idx", trade.entry_idx),
            meta.get("fvg_idx", trade.entry_idx),
        ]
    )
    start_idx = max(0, min(trade.entry_idx - pad_before, earliest_feature_idx - 8))
    end_idx = min(len(df) - 1, trade.exit_idx + pad_after)

    sub = df.iloc[start_idx : end_idx + 1].copy()
    m = len(sub)
    xs = np.arange(m)

    opens = sub["open"].to_numpy(dtype=float)
    highs = sub["high"].to_numpy(dtype=float)
    lows = sub["low"].to_numpy(dtype=float)
    closes = sub["close"].to_numpy(dtype=float)
    times = sub.index

    rel_entry = trade.entry_idx - start_idx
    rel_exit = trade.exit_idx - start_idx

    fig, ax = plt.subplots(figsize=(13.5, 7.2), facecolor="#0b0f19")
    ax.set_facecolor("#0b0f19")

    # 1. Draw Candlesticks
    bull_color = "#22c55e"
    bear_color = "#ef4444"
    candle_width = 0.62

    for k in range(m):
        is_bull = closes[k] >= opens[k]
        col = bull_color if is_bull else bear_color
        ax.vlines(xs[k], lows[k], highs[k], color=col, linewidth=1.15, zorder=3)
        body_low = min(opens[k], closes[k])
        body_h = max(abs(closes[k] - opens[k]), (highs[k] - lows[k]) * 0.04, 1e-4)
        rect = Rectangle(
            (xs[k] - candle_width / 2, body_low),
            candle_width,
            body_h,
            facecolor=col,
            edgecolor=col,
            linewidth=0.8,
            zorder=4,
        )
        ax.add_patch(rect)

    # 2. Draw ICT Structural Zones (Unicorn BB + FVG + Overlap OR Turtle Soup Sweep Level)
    if "ov_low" in meta and "ov_high" in meta:
        bb_low, bb_high = meta["bb_low"], meta["bb_high"]
        fvg_low, fvg_high = meta["fvg_low"], meta["fvg_high"]
        ov_low, ov_high = meta["ov_low"], meta["ov_high"]
        bb_x = max(0, meta.get("bb_idx", trade.entry_idx - 6) - start_idx)
        fvg_x = max(0, meta.get("fvg_idx", trade.entry_idx - 2) - start_idx - 2)
        zone_end_x = min(m - 1, max(rel_entry + 4, rel_exit))

        # Breaker Block Box (Cyan)
        ax.add_patch(
            Rectangle(
                (bb_x - 0.4, bb_low),
                zone_end_x - bb_x + 0.8,
                bb_high - bb_low,
                facecolor="#38bdf8",
                edgecolor="#38bdf8",
                alpha=0.14,
                linestyle="--",
                linewidth=1.2,
                zorder=2,
            )
        )
        ax.text(
            bb_x + 0.2,
            bb_high if trade.direction == "long" else bb_low,
            " Breaker Block (BB)",
            color="#38bdf8",
            fontsize=8.5,
            fontweight="bold",
            va="bottom" if trade.direction == "long" else "top",
            zorder=6,
        )

        # Fair Value Gap Box (Purple)
        ax.add_patch(
            Rectangle(
                (fvg_x - 0.4, fvg_low),
                zone_end_x - fvg_x + 0.8,
                fvg_high - fvg_low,
                facecolor="#a855f7",
                edgecolor="#a855f7",
                alpha=0.18,
                linestyle=":",
                linewidth=1.2,
                zorder=2,
            )
        )
        ax.text(
            fvg_x + 0.2,
            fvg_low if trade.direction == "long" else fvg_high,
            " Fair Value Gap (FVG)",
            color="#d8b4fe",
            fontsize=8.5,
            fontweight="bold",
            va="top" if trade.direction == "long" else "bottom",
            zorder=6,
        )

        # Unicorn Overlap Zone (Gold highlight)
        ax.add_patch(
            Rectangle(
                (fvg_x - 0.2, ov_low),
                zone_end_x - fvg_x + 0.4,
                ov_high - ov_low,
                facecolor="#facc15",
                edgecolor="#facc15",
                alpha=0.34,
                linewidth=1.6,
                zorder=2.5,
            )
        )
        ax.text(
            min(m - 3, fvg_x + 1.2),
            (ov_low + ov_high) / 2,
            "UNICORN OVERLAP (BB ∩ FVG)",
            color="#fef08a",
            fontsize=8.5,
            fontweight="bold",
            va="center",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#0f172a", edgecolor="#facc15", alpha=0.8),
            zorder=7,
        )

        # MSS Level
        if "mss_level" in meta:
            mss = meta["mss_level"]
            ax.plot(
                [bb_x, min(m - 1, fvg_x + 3)],
                [mss, mss],
                color="#38bdf8",
                linestyle="-.",
                linewidth=1.1,
                zorder=5,
            )
            ax.text(
                (bb_x + fvg_x) / 2,
                mss,
                " MSS Break ",
                color="#7dd3fc",
                fontsize=8,
                ha="center",
                va="bottom",
                zorder=6,
            )

    if "sweep_level" in meta:
        sw_lvl = meta["sweep_level"]
        sw_start = max(0, rel_entry - 18)
        ax.plot(
            [sw_start, min(m - 1, rel_entry + 3)],
            [sw_lvl, sw_lvl],
            color="#f59e0b",
            linestyle="--",
            linewidth=1.5,
            zorder=5,
        )
        ax.text(
            sw_start + 0.5,
            sw_lvl,
            f" Liquidity Pool Swept ({sw_lvl:,.2f}) ",
            color="#fbbf24",
            fontsize=8.5,
            fontweight="bold",
            va="bottom" if trade.direction == "short" else "top",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#1e293b", edgecolor="#f59e0b", alpha=0.85),
            zorder=6,
        )
        # Annotate the Turtle Soup rejection candle (bar before market entry)
        rej_x = max(0, rel_entry - 1)
        rej_y = lows[rej_x] if trade.direction == "long" else highs[rej_x]
        ax.annotate(
            "Turtle Soup Raid\n(Sweep & Reject Close In)",
            xy=(rej_x, rej_y),
            xytext=(max(1, rej_x - 7), rej_y + (highs.max() - lows.min()) * (-0.11 if trade.direction == "long" else 0.11)),
            arrowprops=dict(arrowstyle="->", color="#f59e0b", lw=1.5),
            color="#fde68a",
            fontsize=8.5,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="#0f172a", edgecolor="#f59e0b", alpha=0.9),
            zorder=8,
        )

    # 3. Draw TradingView-style Position Risk/Reward Box (Entry -> Exit)
    box_width = max(1.2, rel_exit - rel_entry)
    tp_low = min(trade.entry_price, trade.take_profit)
    tp_h = abs(trade.take_profit - trade.entry_price)
    sl_low = min(trade.entry_price, trade.stop_loss)
    sl_h = abs(trade.entry_price - trade.stop_loss)

    ax.add_patch(
        Rectangle(
            (rel_entry, tp_low),
            box_width,
            tp_h,
            facecolor="#22c55e",
            edgecolor="#22c55e",
            alpha=0.13,
            zorder=1.5,
        )
    )
    ax.add_patch(
        Rectangle(
            (rel_entry, sl_low),
            box_width,
            sl_h,
            facecolor="#ef4444",
            edgecolor="#ef4444",
            alpha=0.15,
            zorder=1.5,
        )
    )

    # Horizontal Entry, SL, TP lines across the trade span
    span_x = [rel_entry, min(m - 1, rel_exit + 1)]
    ax.plot(span_x, [trade.entry_price, trade.entry_price], color="#e2e8f0", linewidth=1.4, linestyle="-", zorder=5)
    ax.plot(span_x, [trade.stop_loss, trade.stop_loss], color="#ef4444", linewidth=1.4, linestyle="--", zorder=5)
    ax.plot(span_x, [trade.take_profit, trade.take_profit], color="#22c55e", linewidth=1.4, linestyle="--", zorder=5)

    # Entry & Exit Markers
    ax.scatter(
        [rel_entry],
        [trade.entry_price],
        color="#38bdf8",
        s=95,
        marker="^" if trade.direction == "long" else "v",
        edgecolors="white",
        linewidths=1.0,
        zorder=9,
        label=f"Entry ({trade.entry_price:,.2f})",
    )
    win = trade.net_pnl > 0
    ax.scatter(
        [rel_exit],
        [trade.exit_price],
        color="#22c55e" if win else "#ef4444",
        s=115,
        marker="*" if win else "X",
        edgecolors="white",
        linewidths=1.0,
        zorder=9,
        label=f"Exit {trade.exit_reason} ({trade.exit_price:,.2f})",
    )

    # Price labels at right edge of trade box
    lbl_x = min(m - 1, rel_exit + 1.2)
    ax.text(lbl_x, trade.entry_price, f" Entry: {trade.entry_price:,.2f}", color="#e2e8f0", fontsize=8.5, va="center", fontweight="bold")
    ax.text(lbl_x, trade.stop_loss, f" SL: {trade.stop_loss:,.2f}", color="#f87171", fontsize=8.5, va="center", fontweight="bold")
    ax.text(lbl_x, trade.take_profit, f" TP: {trade.take_profit:,.2f}", color="#4ade80", fontsize=8.5, va="center", fontweight="bold")

    # 4. Top-Left HUD Summary Card
    outcome_str = "WIN" if win else "LOSS"
    hud_text = (
        f"Symbol: {trade.symbol} (5m) | Model: {trade.sub_type} ({trade.direction.upper()})\n"
        f"Entry Time (NY): {trade.entry_time.strftime('%Y-%m-%d %H:%M')} -> Exit: {trade.exit_time.strftime('%H:%M')} ({trade.exit_reason})\n"
        f"Position Size: {trade.contracts} Micro(s) | Net PnL: {trade.net_pnl:+,.2f} USD ({trade.r_multiple:+.2f}R) [{outcome_str}]"
    )
    ax.text(
        0.015,
        0.965,
        hud_text,
        transform=ax.transAxes,
        fontsize=9.5,
        fontweight="bold",
        color="#f8fafc",
        va="top",
        ha="left",
        bbox=dict(
            boxstyle="round,pad=0.45",
            facecolor="#1e293b",
            edgecolor="#22c55e" if win else "#ef4444",
            linewidth=1.6,
            alpha=0.92,
        ),
        zorder=10,
    )

    # Format X-axis timestamps
    tick_step = max(1, m // 10)
    tick_positions = np.arange(0, m, tick_step)
    tick_labels = [times[idx].strftime("%m-%d\n%H:%M") for idx in tick_positions]
    ax.set_xticks(tick_positions)
    ax.set_xticklabels(tick_labels, fontsize=8, color="#94a3b8")

    y_pad = (highs.max() - lows.min()) * 0.16
    y_min = min(lows.min(), trade.stop_loss, trade.take_profit) - y_pad
    y_max = max(highs.max(), trade.stop_loss, trade.take_profit) + y_pad * 1.35
    ax.set_ylim(y_min, y_max)
    ax.set_xlim(-1, m + 5)

    ax.set_title(
        f"Trade Anatomy #{chart_id} — {trade.symbol} {trade.sub_type} {trade.direction.upper()} "
        f"({trade.net_pnl:+,.2f} USD / {trade.r_multiple:+.2f}R)",
        fontsize=12.5,
        fontweight="bold",
        color="white",
        pad=12,
    )
    ax.set_ylabel("Price", color="#cbd5e1")
    ax.grid(True, alpha=0.14, color="#475569")
    ax.legend(loc="upper right", fontsize=8.5, framealpha=0.4)

    plt.tight_layout()
    out_path = save_dir / f"anatomy_{chart_id}.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_path


def generate_trade_anatomy_gallery(
    df: pd.DataFrame,
    trades: list[ExecutedTrade],
) -> list[tuple[str, ExecutedTrade, Path]]:
    """Pick representative winning & losing Unicorn / Turtle Soup / Confluence trades and plot them."""
    gallery: list[tuple[str, ExecutedTrade, Path]] = []

    unicorn_long_wins = [t for t in trades if t.sub_type == "UNICORN" and t.direction == "long" and t.exit_reason == "TP"]
    unicorn_short_wins = [t for t in trades if t.sub_type == "UNICORN" and t.direction == "short" and t.exit_reason == "TP"]
    ts_unicorn_wins = [t for t in trades if t.sub_type == "TS_UNICORN" and t.exit_reason == "TP"]
    ts_long_wins = [t for t in trades if t.sub_type == "TURTLE_SOUP" and t.direction == "long" and t.exit_reason == "TP"]
    ts_short_wins = [t for t in trades if t.sub_type == "TURTLE_SOUP" and t.direction == "short" and t.exit_reason == "TP"]
    unicorn_losses = [t for t in trades if t.sub_type in {"UNICORN", "TS_UNICORN"} and t.exit_reason == "SL"]

    selections = [
        ("01_unicorn_long_win", "Bullish Unicorn (WIN +2R)", unicorn_long_wins),
        ("02_unicorn_short_win", "Bearish Unicorn (WIN +2R)", unicorn_short_wins),
        ("03_ts_unicorn_aplus_win", "A+ Confluence: TS -> Unicorn (WIN +2R)", ts_unicorn_wins),
        ("04_turtle_soup_long_win", "Bullish Turtle Soup Stop-Hunt (WIN +2R)", ts_long_wins),
        ("05_turtle_soup_short_win", "Bearish Turtle Soup Stop-Hunt (WIN +2R)", ts_short_wins),
        ("06_unicorn_sl_loss", "Unicorn Normal Stop-Loss (-1R Protected by $150 Cap)", unicorn_losses),
    ]

    for chart_id, title_desc, pool in selections:
        if pool:
            chosen = pool[len(pool) // 2]
            path = plot_single_trade_anatomy(df, chosen, chart_id=chart_id)
            gallery.append((title_desc, chosen, path))

    return gallery
