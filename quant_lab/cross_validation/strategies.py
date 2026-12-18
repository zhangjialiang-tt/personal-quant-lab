"""三个标准验证策略：与主引擎、apilot 适配器共用的纯函数信号规则。

信号契约：weights_fn(i, prices_history, current_weights) -> dict | None，
只用 <= i 的历史收盘价，不查看未来数据（与 quant_lab 引擎一致）。
"""
import pandas as pd

from quant_lab import config
from quant_lab.strategies.trend import trend

STRATEGY_NAMES = ("buy_and_hold_510300", "static_60_40", "trend_126")


def buy_and_hold_510300(entry_date):
    """Buy & Hold 100% 510300：入场日收盘发出 100% 信号，此后不再调仓。"""
    entry = pd.Timestamp(entry_date)

    def fn(i, prices, current_weights):
        return {"510300": 1.0} if prices.index[-1] == entry else None
    return fn


def static_60_40(entry_date):
    """Static 60/40：首个交易日收盘发出目标权重，此后不再调仓。"""
    entry = pd.Timestamp(entry_date)

    def fn(i, prices, current_weights):
        return dict(config.TARGET_WEIGHTS) if i == 0 or prices.index[-1] == entry else None
    return fn


def trend_126(entry_date):
    """126 日月频趋势策略：复用 quant_lab.strategies.trend 的预注册规则。"""
    return trend(126, pd.Timestamp(entry_date))


def build_strategy(name, entry_date):
    """按名称构造 weights_fn；未知名称报错。"""
    builders = {
        "buy_and_hold_510300": buy_and_hold_510300,
        "static_60_40": static_60_40,
        "trend_126": trend_126,
    }
    if name not in builders:
        raise ValueError(f"未知验证策略 {name!r}，可选：{', '.join(STRATEGY_NAMES)}")
    return builders[name](entry_date)
