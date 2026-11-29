"""Configuration for CME Micro Futures instruments and Topstep 50K Combine rules."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InstrumentSpec:
    symbol: str            # Topstep Micro symbol (MNQ, MES, MGC)
    yahoo_ticker: str      # Free Yahoo Finance proxy ticker (NQ=F, ES=F, GC=F)
    name: str
    point_value: float     # USD per 1.0 price point for 1 Micro contract
    tick_size: float       # Minimum price increment
    commission_rt: float   # Round-turn commission + exchange fees per contract (USD)
    slippage_ticks: int    # Conservative slippage per side in ticks


INSTRUMENTS: dict[str, InstrumentSpec] = {
    "MNQ": InstrumentSpec(
        symbol="MNQ",
        yahoo_ticker="NQ=F",
        name="Micro E-mini Nasdaq-100",
        point_value=2.0,       # $2 per point ($0.50 per 0.25 tick)
        tick_size=0.25,
        commission_rt=1.20,
        slippage_ticks=2,      # 0.50 pt slippage per side
    ),
    "MES": InstrumentSpec(
        symbol="MES",
        yahoo_ticker="ES=F",
        name="Micro E-mini S&P 500",
        point_value=5.0,       # $5 per point ($1.25 per 0.25 tick)
        tick_size=0.25,
        commission_rt=1.20,
        slippage_ticks=1,      # 0.25 pt slippage per side
    ),
    "MGC": InstrumentSpec(
        symbol="MGC",
        yahoo_ticker="GC=F",
        name="Micro Gold Futures",
        point_value=10.0,      # $10 per point ($1.00 per 0.10 tick)
        tick_size=0.10,
        commission_rt=1.60,
        slippage_ticks=2,      # 0.20 pt slippage per side
    ),
    "MYM": InstrumentSpec(
        symbol="MYM",
        yahoo_ticker="YM=F",
        name="Micro E-mini Dow Jones",
        point_value=0.50,      # $0.50 per point ($0.50 per 1.0 tick)
        tick_size=1.0,
        commission_rt=1.20,
        slippage_ticks=2,
    ),
    "MCL": InstrumentSpec(
        symbol="MCL",
        yahoo_ticker="CL=F",
        name="Micro WTI Crude Oil",
        point_value=100.0,     # $100 per $1.00 oil move ($1.00 per 0.01 tick)
        tick_size=0.01,
        commission_rt=1.50,
        slippage_ticks=2,
    ),
    "M6E": InstrumentSpec(
        symbol="M6E",
        yahoo_ticker="EURUSD=X",
        name="Micro EUR/USD Futures",
        point_value=12500.0,   # $1.25 per 0.0001 pip
        tick_size=0.0001,
        commission_rt=1.00,
        slippage_ticks=1,
    ),
}


@dataclass(frozen=True)
class Topstep50KConfig:
    account_size: float = 50_000.0
    profit_target: float = 3_000.0         # +$3,000 to pass Combine
    max_loss_limit: float = 2_000.0        # $2,000 EOD Trailing MLL
    consistency_ratio: float = 0.50        # Best day <= 50% of total profit (~$1,500)
    risk_per_trade: float = 150.0          # Conservative newbie risk ($150/trade = 7.5% of MLL)
    max_risk_multiplier: float = 1.35      # Skip trade if 1 micro exceeds 1.35x risk_per_trade
    personal_daily_loss_limit: float = 400.0   # Auto-lockout for the day at -$400
    daily_profit_cap: float = 1_000.0          # Auto-lockout to protect 50% consistency
    max_trades_per_day: int = 3
    max_contracts: int = 35                # Topstep 50K allows up to 5 Minis = 50 Micros (35 Micros safe cap)
    eod_flatten_hour: int = 15             # Flatten all trades at 15:50 ET
    eod_flatten_minute: int = 50


DEFAULT_TOPSTEP = Topstep50KConfig()
