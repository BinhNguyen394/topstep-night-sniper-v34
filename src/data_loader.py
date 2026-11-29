"""Historical OHLCV data loader supporting:
1. Databento CME Globex (`GLBX.MDP3`) official 1m/5m continuous futures (`MNQ.c.0`, `MES.c.0`, `MGC.c.0`)
   using the free $125 sign-up credit (with pre-download cost guard).
2. Local custom CSV files (exported from Databento Portal, TradingView, or NinjaTrader).
3. Free Yahoo Finance futures proxies (`NQ=F`, `ES=F`, `GC=F`):
   - `5m` / `15m` up to `60d`
   - `1h` up to `730d` (2 full years multi-season test)
"""

from __future__ import annotations

import os
from pathlib import Path
import pandas as pd
import yfinance as yf

from src.config import INSTRUMENTS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABENTO_CONTINUOUS_MAP = {
    "MNQ": "MNQ.c.0",
    "MES": "MES.c.0",
    "MGC": "MGC.c.0",
}


def _normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize columns and convert index to America/New_York timezone."""
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(c[0]).lower() for c in df.columns]
    else:
        df.columns = [str(c).lower().strip() for c in df.columns]

    # Map common alternative column names
    rename_map = {}
    for col in df.columns:
        if col in {"ts_event", "timestamp", "datetime", "date", "time"}:
            rename_map[col] = "timestamp"
        elif col in {"o", "open_price"}:
            rename_map[col] = "open"
        elif col in {"h", "high_price"}:
            rename_map[col] = "high"
        elif col in {"l", "low_price"}:
            rename_map[col] = "low"
        elif col in {"c", "close_price"}:
            rename_map[col] = "close"
        elif col in {"v", "vol"}:
            rename_map[col] = "volume"
    if rename_map:
        df = df.rename(columns=rename_map)

    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df.set_index("timestamp")

    if "volume" not in df.columns:
        df["volume"] = 0.0

    df = df[["open", "high", "low", "close", "volume"]].copy()
    df = df.dropna(subset=["open", "high", "low", "close"])

    if df.index.tz is None:
        df.index = pd.to_datetime(df.index, utc=True).tz_convert("America/New_York")
    else:
        df.index = pd.to_datetime(df.index).tz_convert("America/New_York")

    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def resample_ohlcv(df: pd.DataFrame, target_interval: str = "5min") -> pd.DataFrame:
    """Resample 1-minute OHLCV dataframe into 5m / 15m / 1h bars."""
    rule = (
        target_interval.replace("m", "min")
        if target_interval.endswith("m") and not target_interval.endswith("min")
        else target_interval
    )
    agg = (
        df.resample(rule, label="left", closed="left")
        .agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            }
        )
        .dropna(subset=["open", "high", "low", "close"])
    )
    return agg


def fetch_databento_ohlcv(
    symbol: str,
    start: str = "2024-11-15",
    end: str = "2026-11-15",
    interval: str = "5m",
    api_key: str | None = None,
    max_cost_usd: float = 15.0,
    dry_run: bool = False,
    use_cache: bool = True,
) -> pd.DataFrame | float:
    """Fetch 1–2 years of official CME Globex futures bars from Databento (`GLBX.MDP3`).

    Automatically checks the exact USD credit cost via `metadata.get_cost` BEFORE downloading
    so the user never accidentally burns through their $125 free credit.
    """
    import databento as db

    cache_path = DATA_DIR / f"{symbol}_databento_{interval}_{start}_{end}.csv"
    if use_cache and not dry_run and cache_path.exists():
        raw = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        return _normalize_ohlcv_df(raw)

    key = api_key or os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise RuntimeError(
            "Missing DATABENTO_API_KEY. Set `export DATABENTO_API_KEY='db-...'` "
            "or pass `--api-key db-...` to fetch_databento.py."
        )

    client = db.Historical(key)
    db_symbol = DATABENTO_CONTINUOUS_MAP.get(symbol, f"{symbol}.c.0")

    # 1. Check exact cost before pulling data
    est_cost = float(
        client.metadata.get_cost(
            dataset="GLBX.MDP3",
            symbols=[db_symbol],
            stype_in="continuous",
            schema="ohlcv-1m",
            start=start,
            end=end,
        )
    )
    print(
        f"  [Databento Cost Guard] {symbol} ({db_symbol}) | {start} -> {end} | "
        f"Schema: ohlcv-1m | Estimated Cost: ${est_cost:.2f} USD (Free credit: $125.00)"
    )

    if dry_run:
        return est_cost

    if est_cost > max_cost_usd:
        raise RuntimeError(
            f"Estimated Databento cost ${est_cost:.2f} exceeds safety limit ${max_cost_usd:.2f}. "
            f"Increase --max-cost if you want to proceed."
        )

    # 2. Download 1-minute bars and convert to DataFrame
    store = client.timeseries.get_range(
        dataset="GLBX.MDP3",
        symbols=[db_symbol],
        stype_in="continuous",
        schema="ohlcv-1m",
        start=start,
        end=end,
    )
    df_1m = store.to_df()
    df_1m = _normalize_ohlcv_df(df_1m)

    if interval in {"1m", "1min"}:
        df_out = df_1m
    else:
        df_out = resample_ohlcv(df_1m, target_interval=interval)

    df_to_save = df_out.copy()
    df_to_save.index = df_to_save.index.tz_convert("UTC")
    df_to_save.to_csv(cache_path)
    print(f"  [Databento Saved] {len(df_out):,} bars ({interval}) -> {cache_path}")
    return df_out


def load_custom_csv(csv_path: str | Path, target_interval: str | None = None) -> pd.DataFrame:
    """Load any custom OHLCV CSV/TSV without needing paid APIs or credit cards.

    Supports out-of-the-box:
      1. MetaTrader 5 (MT5 Demo -> Ctrl+U -> Bars -> Export Bars): tab-separated `<DATE> <TIME> <OPEN> ...`
      2. HistData.com free 1m archives: semicolon-separated `YYYYMMDD HHMMSS;Open;High;Low;Close;Volume`
      3. Standard TradingView / NinjaTrader / Databento CSVs.
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Custom CSV not found: {path}")

    # Peek first line to detect separator (tab, semicolon, or comma)
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        first_line = f.readline()

    if "\t" in first_line:
        raw = pd.read_csv(path, sep="\t")
        # MT5 format: <DATE>, <TIME>, <OPEN>, <HIGH>, <LOW>, <CLOSE>, <TICKVOL>
        cols_clean = {c: c.strip("<>").lower() for c in raw.columns}
        raw = raw.rename(columns=cols_clean)
        if "date" in raw.columns and "time" in raw.columns:
            # MT5 Server Time (EET/EEST) is always New York time + 7 hours
            dt_naive = pd.to_datetime(
                raw["date"].astype(str) + " " + raw["time"].astype(str),
                errors="coerce",
            )
            dt_ny = (dt_naive - pd.Timedelta(hours=7)).dt.tz_localize(
                "America/New_York", ambiguous="NaT", nonexistent="shift_forward"
            )
            raw["timestamp"] = dt_ny.dt.tz_convert("UTC")
            raw = raw.dropna(subset=["timestamp"]).drop(columns=["date", "time"])
        if "tickvol" in raw.columns and "volume" not in raw.columns:
            raw = raw.rename(columns={"tickvol": "volume"})
    elif ";" in first_line:
        # HistData format: 20250102 093000;21500.0;21510.0;21495.0;21505.0;0
        raw = pd.read_csv(
            path,
            sep=";",
            header=None,
            names=["timestamp", "open", "high", "low", "close", "volume"],
        )
        raw["timestamp"] = pd.to_datetime(raw["timestamp"], format="%Y%m%d %H%M%S", utc=True, errors="coerce")
    else:
        raw = pd.read_csv(path)
        if "timestamp" not in [c.lower() for c in raw.columns] and "ts_event" not in [
            c.lower() for c in raw.columns
        ]:
            raw = pd.read_csv(path, index_col=0, parse_dates=True)

    df = _normalize_ohlcv_df(raw)
    if target_interval:
        df = resample_ohlcv(df, target_interval=target_interval)
    return df


def fetch_yahoo_ohlcv(
    symbol: str,
    interval: str = "5m",
    period: str = "60d",
    use_cache: bool = True,
) -> pd.DataFrame:
    """Download OHLCV data for MNQ/MES/MGC using Yahoo Finance futures proxies."""
    spec = INSTRUMENTS[symbol]
    cache_path = DATA_DIR / f"{symbol}_{interval}_{period}.csv"

    if use_cache and cache_path.exists():
        df = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True).tz_convert("America/New_York")
        return df

    raw = yf.download(
        tickers=spec.yahoo_ticker,
        period=period,
        interval=interval,
        auto_adjust=False,
        progress=False,
        prepost=True,
    )
    if raw is None or raw.empty:
        raise RuntimeError(f"Failed to download Yahoo Finance data for {symbol} ({spec.yahoo_ticker})")

    df = _normalize_ohlcv_df(raw)
    df_to_save = df.copy()
    df_to_save.index = df_to_save.index.tz_convert("UTC")
    df_to_save.to_csv(cache_path)
    return df


def fetch_yahoo_1m_30d(symbol: str, weeks: int = 4, use_cache: bool = True) -> pd.DataFrame:
    """Bypass Yahoo's single-request 7-day 1m limit by stitching 7-day chunks over the last 28-30 days.

    Also auto-appends new 1m bars to existing local cache so history grows over time for free.
    """
    from datetime import datetime, timedelta, timezone

    spec = INSTRUMENTS[symbol]
    cache_path = DATA_DIR / f"{symbol}_1m_30d.csv"

    existing_df: pd.DataFrame | None = None
    if use_cache and cache_path.exists():
        raw_cached = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        existing_df = _normalize_ohlcv_df(raw_cached)
        if len(existing_df) > 20_000:
            return existing_df

    now_utc = datetime.now(timezone.utc)
    chunks: list[pd.DataFrame] = []
    if existing_df is not None:
        chunks.append(existing_df)

    for w in range(weeks):
        end_dt = now_utc - timedelta(days=w * 7)
        start_dt = end_dt - timedelta(days=7)
        raw = yf.download(
            tickers=spec.yahoo_ticker,
            start=start_dt.strftime("%Y-%m-%d"),
            end=end_dt.strftime("%Y-%m-%d"),
            interval="1m",
            auto_adjust=False,
            progress=False,
            prepost=True,
        )
        if raw is not None and not raw.empty:
            chunks.append(_normalize_ohlcv_df(raw))

    if not chunks:
        raise RuntimeError(f"Failed to fetch 1m 30d chunks for {symbol}")

    full_df = pd.concat(chunks).sort_index()
    full_df = full_df[~full_df.index.duplicated(keep="last")]

    df_to_save = full_df.copy()
    df_to_save.index = df_to_save.index.tz_convert("UTC")
    df_to_save.to_csv(cache_path)
    return full_df
