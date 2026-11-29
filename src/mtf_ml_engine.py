"""Step 1 & Step 2 Upgrade:
1. Multi-Timeframe (MTF) ICT Strategy Fusion (15m HTF Structure/Discount-Premium + 5m/1m Unicorn & Turtle Soup)
2. Walk-Forward Machine Learning Meta-Labeling Filter (Strictly causal, zero look-ahead, train-before-preprocess)

Follows `ml-best-practices`:
- Strict chronological walk-forward split (only past trades with `exit_time < current_signal_time` used to train)
- Preprocessing (`SimpleImputer` + `StandardScaler`) fitted strictly inside each training fold via `Pipeline`
- Compares Naive Baseline (No ML), Logistic Regression, Random Forest, and Gradient Boosting
"""

from __future__ import annotations

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.backtester import BacktestResult, run_backtest
from src.config import DEFAULT_TOPSTEP, INSTRUMENTS
from src.data_loader import fetch_yahoo_1m_30d, fetch_yahoo_ohlcv
from src.ict_detectors import compute_indicators
from src.strategies import TradeSignal, generate_signals
from src.topstep_sim import run_topstep_monte_carlo
from src.visualizer import OUTPUT_DIR

FEATURE_NAMES = [
    "is_unicorn",
    "direction_num",
    "sl_atr_ratio",
    "body_atr_ratio",
    "range_atr_ratio",
    "ema_trend_align",
    "discount_premium_depth",
    "htf_trend_align",
    "htf_disc_prem_align",
    "in_ny_am_kz",
    "zone_quality_ratio",
]


def attach_causal_htf_context(df_ltf: pd.DataFrame, df_htf: pd.DataFrame) -> pd.DataFrame:
    """Causally merge completed 15m HTF indicators onto 5m or 1m LTF bars (using merge_asof backward).

    Note: We shift HTF bars by 1 HTF period before merging so that an LTF bar at 09:35 only sees
    the *already closed* 09:15–09:30 15m candle, never the still-forming 09:30–09:45 candle!
    """
    ltf = compute_indicators(df_ltf).copy()
    htf = compute_indicators(df_htf).copy()

    htf_closed = pd.DataFrame(
        {
            "htf_close": htf["close"].shift(1),
            "htf_ema_fast": htf["ema_fast"].shift(1),
            "htf_ema_slow": htf["ema_slow"].shift(1),
            "htf_eq_50": htf["eq_50"].shift(1),
            "htf_atr": htf["atr"].shift(1),
        },
        index=htf.index,
    ).dropna()

    merged = pd.merge_asof(
        ltf.sort_index(),
        htf_closed.sort_index(),
        left_index=True,
        right_index=True,
        direction="backward",
    )
    return merged


def extract_signal_features(df_mtf: pd.DataFrame, sig: TradeSignal) -> np.ndarray:
    """Extract strictly causal numerical feature vector at `sig.signal_idx`."""
    i = sig.signal_idx
    row = df_mtf.iloc[i]
    atr = max(float(row["atr"]), 1e-6)
    close = float(row["close"])
    dir_num = 1.0 if sig.direction == "long" else -1.0

    is_unicorn = 1.0 if sig.sub_type in {"UNICORN", "TS_UNICORN"} else 0.0
    sl_atr = abs(sig.entry_price - sig.stop_loss) / atr
    body_atr = float(row["body"]) / atr
    range_atr = float(row["range"]) / atr

    ema_diff_atr = (float(row["ema_fast"]) - float(row["ema_slow"])) / atr
    ema_trend_align = ema_diff_atr * dir_num

    eq_50 = float(row["eq_50"]) if not np.isnan(row["eq_50"]) else close
    # Positive when Long is below eq_50 (Discount) or Short is above eq_50 (Premium)
    discount_premium_depth = ((eq_50 - close) / atr) * dir_num

    htf_atr = max(float(row.get("htf_atr", atr)) if not np.isnan(row.get("htf_atr", np.nan)) else atr, 1e-6)
    htf_ema_f = float(row.get("htf_ema_fast", close)) if not np.isnan(row.get("htf_ema_fast", np.nan)) else close
    htf_ema_s = float(row.get("htf_ema_slow", close)) if not np.isnan(row.get("htf_ema_slow", np.nan)) else close
    htf_eq = float(row.get("htf_eq_50", close)) if not np.isnan(row.get("htf_eq_50", np.nan)) else close

    htf_trend_align = ((htf_ema_f - htf_ema_s) / htf_atr) * dir_num
    htf_disc_prem_align = ((htf_eq - close) / htf_atr) * dir_num

    in_ny_am = 1.0 if bool(row["in_ny_am_kz"]) else 0.0

    meta = sig.meta or {}
    if "ov_low" in meta and "ov_high" in meta:
        zone_q = (float(meta["ov_high"]) - float(meta["ov_low"])) / atr
    else:
        zone_q = body_atr / max(range_atr, 1e-6)

    return np.array(
        [
            is_unicorn,
            dir_num,
            sl_atr,
            body_atr,
            range_atr,
            ema_trend_align,
            discount_premium_depth,
            htf_trend_align,
            htf_disc_prem_align,
            in_ny_am,
            zone_q,
        ],
        dtype=float,
    )


def filter_mtf_aligned_signals(df_mtf: pd.DataFrame, signals: list[TradeSignal]) -> list[TradeSignal]:
    """Step 1: Multi-Timeframe ICT Rule Filter.

    Keep signals where either:
    - HTF (15m) trend aligns with trade direction, OR
    - Price is in HTF (15m) Discount for Long / HTF Premium for Short (classic ICT HTF POI reversal).
    Rejects signals that are BOTH counter-HTF-trend AND in the wrong half of the 15m dealing range.
    """
    filtered: list[TradeSignal] = []
    for s in signals:
        feats = extract_signal_features(df_mtf, s)
        htf_trend_align = feats[7]
        htf_disc_prem_align = feats[8]
        sl_atr = feats[2]

        # Must be either aligned with 15m trend OR deep in 15m Discount (for Long) / Premium (for Short)
        if (htf_trend_align >= -0.05 or htf_disc_prem_align >= 0.10) and sl_atr <= 2.4:
            filtered.append(s)
    return filtered


def run_walk_forward_ml_filter(
    df_mtf: pd.DataFrame,
    candidate_signals: list[TradeSignal],
    symbol: str = "MNQ",
    prob_threshold: float = 0.45,
) -> tuple[dict[str, list[TradeSignal]], pd.DataFrame, np.ndarray]:
    """Step 2: Walk-Forward ML Meta-Labeling.

    Simulates every candidate signal without daily lockouts first to observe its raw outcome label
    (y=1 if net_pnl > 0 else 0) and exit timestamp. Then iterates chronologically:
    at signal k, trains the Pipeline ONLY on past signals j < k whose `exit_time <= signal_k.time`.
    """
    spec = INSTRUMENTS[symbol]

    # Map each signal to its standalone trade outcome & exit_idx (for strict causal label availability)
    X_list: list[np.ndarray] = []
    y_list: list[int] = []
    exit_indices: list[int] = []
    valid_signals: list[TradeSignal] = []

    for sig in candidate_signals:
        single_res = run_backtest(df_mtf, [sig], spec=spec, strategy_name="probe", cfg=DEFAULT_TOPSTEP)
        if not single_res.trades:
            continue
        tr = single_res.trades[0]
        X_list.append(extract_signal_features(df_mtf, sig))
        y_list.append(1 if tr.net_pnl > 0 else 0)
        exit_indices.append(tr.exit_idx)
        valid_signals.append(sig)

    X = np.vstack(X_list)
    y = np.array(y_list, dtype=int)
    n_samples = len(valid_signals)

    warmup = max(25, int(n_samples * 0.35))

    def _make_pipe(model_kind: str) -> Pipeline:
        if model_kind == "logreg":
            clf = LogisticRegression(C=0.5, class_weight="balanced", max_iter=500, random_state=42)
        elif model_kind == "rf":
            clf = RandomForestClassifier(
                n_estimators=120,
                max_depth=3,
                min_samples_leaf=5,
                class_weight="balanced",
                random_state=42,
            )
        else:
            clf = HistGradientBoostingClassifier(
                max_depth=3,
                min_samples_leaf=6,
                max_iter=80,
                learning_rate=0.06,
                random_state=42,
            )
        return Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", clf),
            ]
        )

    model_kinds = ["logreg", "rf", "gbdt"]
    filtered_by_model: dict[str, list[TradeSignal]] = {k: [] for k in model_kinds}
    oos_preds: dict[str, list[int]] = {k: [] for k in model_kinds}
    oos_probs: dict[str, list[float]] = {k: [] for k in model_kinds}
    oos_trues: list[int] = []

    last_fit_step = -999
    pipes: dict[str, Pipeline] = {}

    for k in range(n_samples):
        sig_k = valid_signals[k]
        if k < warmup:
            # During initial warm-up window, rely on MTF rule filter
            for mk in model_kinds:
                filtered_by_model[mk].append(sig_k)
            continue

        # Strictly causal training set: only past trades that have ALREADY EXITED before sig_k fires!
        train_mask = [j for j in range(k) if exit_indices[j] < sig_k.signal_idx]
        if len(train_mask) < 20 or len(set(y[train_mask])) < 2:
            for mk in model_kinds:
                filtered_by_model[mk].append(sig_k)
            continue

        # Refit periodically (every 8 signals) strictly on past completed trades
        if (k - last_fit_step) >= 8 or not pipes:
            X_train = X[train_mask]
            y_train = y[train_mask]
            for mk in model_kinds:
                p = _make_pipe(mk)
                p.fit(X_train, y_train)
                pipes[mk] = p
            last_fit_step = k

        oos_trues.append(int(y[k]))
        x_k = X[k : k + 1]
        for mk in model_kinds:
            prob_win = float(pipes[mk].predict_proba(x_k)[0, 1])
            pred_cls = 1 if prob_win >= prob_threshold else 0
            oos_probs[mk].append(prob_win)
            oos_preds[mk].append(pred_cls)
            if pred_cls == 1:
                filtered_by_model[mk].append(sig_k)

    # Evaluate Out-of-Sample classification metrics
    eval_rows = []
    y_true_arr = np.array(oos_trues, dtype=int)
    for mk in model_kinds:
        y_pred_arr = np.array(oos_preds[mk], dtype=int)
        y_prob_arr = np.array(oos_probs[mk], dtype=float)
        tn, fp, fn, tp = confusion_matrix(y_true_arr, y_pred_arr, labels=[0, 1]).ravel()
        eval_rows.append(
            {
                "ml_model": mk,
                "oos_samples": len(y_true_arr),
                "kept_trades": int(y_pred_arr.sum()),
                "rejected_trades": int((1 - y_pred_arr).sum()),
                "base_win_rate": round(float(y_true_arr.mean() * 100), 1),
                "filtered_win_rate": round(float(precision_score(y_true_arr, y_pred_arr, zero_division=0) * 100), 1),
                "accuracy": round(float(accuracy_score(y_true_arr, y_pred_arr) * 100), 1),
                "f1_score": round(float(f1_score(y_true_arr, y_pred_arr, zero_division=0)), 3),
                "roc_auc": round(float(roc_auc_score(y_true_arr, y_prob_arr)), 3) if len(set(y_true_arr)) > 1 else 0.5,
                "tp_wins_kept": int(tp),
                "tn_losses_blocked": int(tn),
                "fp_losses_taken": int(fp),
                "fn_wins_missed": int(fn),
            }
        )

    # Fit final Random Forest on full dataset purely to inspect feature importances
    rf_full = _make_pipe("rf")
    rf_full.fit(X, y)
    importances = rf_full.named_steps["clf"].feature_importances_

    return filtered_by_model, pd.DataFrame(eval_rows), importances


def plot_mtf_ml_upgrade(
    results_map: dict[str, BacktestResult],
    mc_map: dict[str, dict],
    importances: np.ndarray,
    save_path: Path | None = None,
) -> Path:
    """Plot 3-panel visual comparison of Baseline vs MTF vs MTF + ML Meta-Labeling + Feature Importance."""
    plt.style.use("dark_background")
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.5))

    colors = {
        "1. Base 5m Portfolio": "#94a3b8",
        "2. Step 1: MTF (15m+5m)": "#38bdf8",
        "3. Step 2: MTF + ML (LogReg)": "#f59e0b",
        "4. Step 2: MTF + ML (RandomForest)": "#22c55e",
        "5. Step 2: MTF + ML (GradientBoost)": "#a855f7",
    }

    # Panel 1: Equity Curves
    for label, res in results_map.items():
        eq = res.equity_curve
        mc = mc_map[label]
        ax1.plot(
            eq.index,
            eq.values,
            label=f"{label} ({res.metrics['net_pnl']:+,.0f}$ | Pass {mc['mc_pass_rate']:.0f}%)",
            color=colors.get(label, "#22c55e"),
            linewidth=2.2 if "RandomForest" in label or "MTF (" in label else 1.5,
        )
    ax1.axhline(DEFAULT_TOPSTEP.account_size + DEFAULT_TOPSTEP.profit_target, color="#22c55e", linestyle=":", label="Target (+$3,000)")
    ax1.set_title("MNQ Equity Curve: Base vs MTF vs MTF+ML", fontsize=11.5, fontweight="bold")
    ax1.set_ylabel("Account Balance ($)")
    ax1.tick_params(axis="x", rotation=30, labelsize=8)
    ax1.grid(True, alpha=0.18)
    ax1.legend(fontsize=7.8, loc="best", framealpha=0.35)

    # Panel 2: Topstep Pass Rate vs Max Drawdown
    labels_short = ["Base 5m", "MTF (15m+5m)", "MTF+LogReg", "MTF+RF", "MTF+GBDT"]
    pass_rates = [mc_map[k]["mc_pass_rate"] for k in results_map.keys()]
    max_dds = [results_map[k].metrics["max_dd_usd"] for k in results_map.keys()]
    x = np.arange(len(labels_short))
    bars = ax2.bar(x, pass_rates, color=[colors[k] for k in results_map.keys()], width=0.52, alpha=0.9)
    for b, dd in zip(bars, max_dds):
        h = b.get_height()
        ax2.text(
            b.get_x() + b.get_width() / 2,
            h + 1.5,
            f"{h:.1f}%\n(DD ${dd:.0f})",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels_short, rotation=18, fontsize=8.5)
    ax2.set_ylim(0, 112)
    ax2.set_ylabel("Topstep 50K Pass Rate (%)")
    ax2.set_title("Topstep 50K Monte Carlo Pass Rate & Max DD", fontsize=11.5, fontweight="bold")
    ax2.grid(True, axis="y", alpha=0.18)

    # Panel 3: ML Feature Importance
    order = np.argsort(importances)
    sorted_names = [FEATURE_NAMES[idx] for idx in order]
    sorted_vals = importances[order] * 100.0
    ax3.barh(sorted_names, sorted_vals, color="#38bdf8", alpha=0.88)
    for idx_b, val in enumerate(sorted_vals):
        ax3.text(val + 0.4, idx_b, f"{val:.1f}%", va="center", fontsize=8)
    ax3.set_xlim(0, max(sorted_vals) * 1.22)
    ax3.set_xlabel("Importance (%)")
    ax3.set_title("ML Meta-Labeling Feature Importance (MNQ)", fontsize=11.5, fontweight="bold")
    ax3.grid(True, axis="x", alpha=0.18)

    plt.tight_layout()
    out = save_path or (OUTPUT_DIR / "mtf_ml_upgrade_comparison.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out


def main() -> None:
    print("=" * 95)
    print("STEP 1 (MULTI-TIMEFRAME FUSION) + STEP 2 (WALK-FORWARD ML META-LABELING) ON MNQ")
    print("=" * 95)

    spec = INSTRUMENTS["MNQ"]
    df_5m = fetch_yahoo_ohlcv("MNQ", interval="5m", period="60d", use_cache=True)
    df_15m = fetch_yahoo_ohlcv("MNQ", interval="15m", period="60d", use_cache=True)
    df_1m = fetch_yahoo_1m_30d("MNQ", weeks=4, use_cache=True)

    # Attach strictly causal closed-bar 15m HTF context onto 5m & 1m bars
    df_5m_mtf = attach_causal_htf_context(df_5m, df_15m)
    df_1m_mtf = attach_causal_htf_context(df_1m, df_15m)

    # Generate base candidate signals on 5m (Unicorn + Turtle Soup)
    _, base_5m_signals = generate_signals(df_5m, strategy="combined_portfolio", rr_ratio=2.0)

    # Step 1: Multi-Timeframe ICT Filter (15m HTF Structure + Discount/Premium alignment)
    mtf_5m_signals = filter_mtf_aligned_signals(df_5m_mtf, base_5m_signals)

    # Step 2: Walk-Forward ML Meta-Labeling Filter on MTF signals
    ml_signals_map, ml_eval_df, importances = run_walk_forward_ml_filter(
        df_5m_mtf,
        base_5m_signals,
        symbol="MNQ",
        prob_threshold=0.46,
    )

    # Also test 1m Turtle Soup + 15m HTF MTF Filter
    _, base_1m_ts = generate_signals(df_1m, strategy="turtle_soup_only", rr_ratio=2.0)
    mtf_1m_ts = filter_mtf_aligned_signals(df_1m_mtf, base_1m_ts)

    configs = [
        ("1. Base 5m Portfolio", df_5m_mtf, base_5m_signals),
        ("2. Step 1: MTF (15m+5m)", df_5m_mtf, mtf_5m_signals),
        ("3. Step 2: MTF + ML (LogReg)", df_5m_mtf, filter_mtf_aligned_signals(df_5m_mtf, ml_signals_map["logreg"])),
        ("4. Step 2: MTF + ML (RandomForest)", df_5m_mtf, filter_mtf_aligned_signals(df_5m_mtf, ml_signals_map["rf"])),
        ("5. Step 2: MTF + ML (GradientBoost)", df_5m_mtf, filter_mtf_aligned_signals(df_5m_mtf, ml_signals_map["gbdt"])),
    ]

    results_map: dict[str, BacktestResult] = {}
    mc_map: dict[str, dict] = {}
    rows = []

    for label, df_used, sigs in configs:
        res = run_backtest(df_used, sigs, spec=spec, strategy_name=label, cfg=DEFAULT_TOPSTEP)
        mc = run_topstep_monte_carlo(res.daily_pnl, cfg=DEFAULT_TOPSTEP, n_sims=1000, max_days=60)
        results_map[label] = res
        mc_map[label] = mc
        m = res.metrics
        rows.append(
            {
                "tier": label,
                "timeframe": "15m -> 5m",
                "trades": m["trades"],
                "win_rate": round(m["win_rate"], 1),
                "profit_factor": round(m["profit_factor"], 2),
                "net_pnl": round(m["net_pnl"], 2),
                "avg_r": round(m["avg_r"], 2),
                "max_dd_usd": round(m["max_dd_usd"], 2),
                "mc_pass_rate": round(mc["mc_pass_rate"], 1),
                "mc_fail_rate": round(mc["mc_fail_rate"], 1),
                "median_pass_days": round(mc["median_pass_days"], 1),
            }
        )

    # Add 1m MTF Sniper row
    res_1m_mtf = run_backtest(df_1m_mtf, mtf_1m_ts, spec=spec, strategy_name="1m_MTF_TS", cfg=DEFAULT_TOPSTEP)
    mc_1m_mtf = run_topstep_monte_carlo(res_1m_mtf.daily_pnl, cfg=DEFAULT_TOPSTEP, n_sims=1000, max_days=60)
    m1 = res_1m_mtf.metrics
    rows.append(
        {
            "tier": "Bonus: 15m HTF -> 1m Turtle Soup Sniper",
            "timeframe": "15m -> 1m (30d)",
            "trades": m1["trades"],
            "win_rate": round(m1["win_rate"], 1),
            "profit_factor": round(m1["profit_factor"], 2),
            "net_pnl": round(m1["net_pnl"], 2),
            "avg_r": round(m1["avg_r"], 2),
            "max_dd_usd": round(m1["max_dd_usd"], 2),
            "mc_pass_rate": round(mc_1m_mtf["mc_pass_rate"], 1),
            "mc_fail_rate": round(mc_1m_mtf["mc_fail_rate"], 1),
            "median_pass_days": round(mc_1m_mtf["median_pass_days"], 1),
        }
    )

    summary_df = pd.DataFrame(rows)
    summary_df.to_csv(OUTPUT_DIR / "mtf_ml_upgrade_summary.csv", index=False)
    ml_eval_df.to_csv(OUTPUT_DIR / "ml_walk_forward_metrics.csv", index=False)
    chart_path = plot_mtf_ml_upgrade(results_map, mc_map, importances)

    print("\n--- WALK-FORWARD OUT-OF-SAMPLE ML CLASSIFICATION METRICS ---")
    print(ml_eval_df.to_string(index=False))

    print("\n--- TOPSTEP 50K PERFORMANCE: BASE vs STEP 1 (MTF) vs STEP 2 (MTF + ML) ---")
    pd.set_option("display.max_columns", 20)
    pd.set_option("display.width", 145)
    print(summary_df.to_string(index=False))
    print(f"\nSaved MTF + ML comparison chart to: {chart_path}")


if __name__ == "__main__":
    main()
