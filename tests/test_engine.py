"""核心单元测试：资金守恒、零费率对照、无未来函数校验。"""
import numpy as np
import pandas as pd
import pytest

from quant_lab import config
from quant_lab.engine.backtester import Backtester, buy_and_hold
from quant_lab.engine.metrics import all_metrics, max_drawdown, underwater_days, cagr
from quant_lab.strategies.rebalance import periodic_rebalance, threshold_rebalance


def make_prices(days=30, seed=42):
    idx = pd.bdate_range("2024-01-01", periods=days)
    rng = np.random.default_rng(seed)
    a = 10 * np.cumprod(1 + rng.normal(0.001, 0.01, days))
    b = 100 * np.cumprod(1 + rng.normal(0.0005, 0.003, days))
    return pd.DataFrame({"510300": a, "511010": b}, index=idx)


def zero_cost_config(monkeypatch):
    monkeypatch.setattr(config, "COMMISSION_RATE", 0.0)
    monkeypatch.setattr(config, "SLIPPAGE_RATE", 0.0)


def test_capital_conservation_zero_cost(monkeypatch):
    """零费率 + 恒定价格下，现金+持仓市值恒等于初始资金（份额守恒）。"""
    zero_cost_config(monkeypatch)
    prices = make_prices()
    prices[:] = 10.0  # 恒定价格：剥离市场损益，只验证交易记账
    opens = prices.copy()
    bt = Backtester(prices, opens, periodic_rebalance(5))
    equity, cost, cnt = bt.run(100_000)
    assert cost == 0.0
    assert cnt > 0
    assert (equity == 100_000).all()  # 交易不产生损益


def test_cost_reduces_equity_with_fees():
    """有摩擦时，恒定价格下每次调仓都产生成本，净值应低于初始资金。"""
    prices = make_prices()
    prices[:] = 10.0  # 恒定价格，剥离市场损益
    opens = prices.copy()
    bt = Backtester(prices, opens, periodic_rebalance(5))
    eq_cost, cost, _ = bt.run(100_000)
    assert cost > 0
    assert eq_cost.iloc[-1] < 100_000  # 成本使净值低于初始
    assert abs(eq_cost.iloc[-1] - (100_000 - cost)) < 1e-6  # 期末净值 = 初始 - 总成本


def test_no_lookahead_execution(monkeypatch):
    """T 日信号必须在 T+1 执行：T 日收盘价不影响 T 日之前的净值路径。"""
    zero_cost_config(monkeypatch)
    prices = make_prices()
    opens = prices.copy()

    # 每日再平衡 vs 永不再平衡，两者首日执行前的净值必须相同
    bt_daily = Backtester(prices, opens, lambda i, p, w: {"510300": 0.5, "511010": 0.5})
    eq_daily, _, cnt_daily = bt_daily.run(100_000)
    assert eq_daily.iloc[0] == 100_000  # 首日收盘才出信号，当天不可能已调仓
    # 末日信号无次日可执行；信号在隔日触发→执行交替下，执行次数严格少于信号日数
    assert 0 < cnt_daily < len(prices) - 1

    # 直接验证 T+1 执行：仅首日收盘发信号，次日（恒定价格）执行后权重应精确到位
    prices_const = make_prices()
    prices_const[:] = 10.0
    bt_once = Backtester(prices_const, prices_const.copy(),
                         lambda i, p, w: {"510300": 0.5, "511010": 0.5} if i == 0 else None)
    eq_once, _, cnt_once = bt_once.run(100_000)
    assert cnt_once == 1
    assert eq_once.iloc[0] == 100_000   # 信号日（首日）收盘未调仓
    assert eq_once.iloc[1] == 100_000   # 次日开盘已按目标执行（零费率+恒价）


def test_threshold_trigger():
    prices = make_prices()
    fn = threshold_rebalance(0.02)
    # 满仓权益时偏离 40%，必须触发
    assert fn(10, prices, {"510300": 1.0, "511010": 0.0}) is not None
    # 已在目标权重附近时不触发
    assert fn(10, prices, {"510300": 0.60, "511010": 0.40}) is None


def test_max_drawdown_known_series():
    eq = pd.Series([100, 120, 90, 80, 110, 130],
                   index=pd.bdate_range("2024-01-01", periods=6))
    mdd, peak, trough = max_drawdown(eq)
    assert abs(mdd - (80 / 120 - 1)) < 1e-12
    assert peak == eq.index[1] and trough == eq.index[3]


def test_underwater_days():
    eq = pd.Series([100, 120, 90, 80, 110, 130],
                   index=pd.bdate_range("2024-01-01", periods=6))
    # 高点 120 后：90,80,110 三天低于前高，第 6 天创新高
    assert underwater_days(eq) == 3


def test_cagr():
    idx = pd.bdate_range("2020-01-01", periods=253)  # 约 1 年
    eq = pd.Series(np.linspace(100, 110, 253), index=idx)
    assert 0.09 < cagr(eq) < 0.11
