"""核心绩效指标计算：CAGR、最大回撤、卡玛、夏普、最长水下天数。"""
import numpy as np
import pandas as pd

from quant_lab import config


def cagr(equity: pd.Series) -> float:
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    return float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1)


def max_drawdown(equity: pd.Series):
    """返回 (max_dd, peak_date, trough_date)。max_dd 为负数。"""
    running_max = equity.cummax()
    dd = equity / running_max - 1.0
    mdd = float(dd.min())
    trough = dd.idxmin()
    peak = equity.loc[:trough].idxmax()
    return mdd, peak, trough


def underwater_days(equity: pd.Series) -> int:
    """最长水下套牢交易日数（从高点回撤到重新创新高）。"""
    running_max = equity.cummax()
    is_dd = equity < running_max
    longest = cur = 0
    for flag in is_dd:
        cur = cur + 1 if flag else 0
        longest = max(longest, cur)
    return longest


def sharpe_ratio(equity: pd.Series, rf: float = None) -> float:
    rf = config.RISK_FREE_RATE if rf is None else rf
    ret = equity.pct_change().dropna()
    excess = ret - rf / config.TRADING_DAYS_PER_YEAR
    return float(excess.mean() / excess.std() * np.sqrt(config.TRADING_DAYS_PER_YEAR))


def all_metrics(equity: pd.Series, total_cost: float = 0.0, rebalance_count: int = 0) -> dict:
    mdd, peak, trough = max_drawdown(equity)
    c = cagr(equity)
    return {
        "CAGR": c,
        "MaxDD": mdd,
        "DD_peak": peak.date(),
        "DD_trough": trough.date(),
        "Calmar": c / abs(mdd) if mdd != 0 else np.nan,
        "Sharpe": sharpe_ratio(equity),
        "UnderwaterDays": underwater_days(equity),
        "TotalCost": total_cost,
        "RebalanceCount": rebalance_count,
    }
