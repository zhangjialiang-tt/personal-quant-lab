"""六级轨迹契约与自研引擎旁路适配器测试。"""
import json

import pandas as pd
import pytest

from quant_lab.cross_validation.primary_adapter import run_primary
from quant_lab.cross_validation.strategies import (
    STRATEGY_NAMES, build_strategy, buy_and_hold_510300, static_60_40,
)
from quant_lab.engine.backtester import Costs
from quant_lab.research import source_id


def _market(days=20, price=10.0):
    idx = pd.bdate_range("2024-01-02", periods=days, name="trade_date")
    vals = [price + i * 0.01 for i in range(days)]
    prices = pd.DataFrame({"510300": vals, "511010": vals}, index=idx)
    return prices, prices.copy()


def test_strategy_signal_determinism():
    prices, _ = _market()
    entry = prices.index[0]
    # 相同输入两次构造，信号序列完全一致
    for name in STRATEGY_NAMES:
        outs = []
        for _ in range(2):
            recs = []
            fn = build_strategy(name, entry)
            for i in range(len(prices)):
                w = fn(i, prices.iloc[:i + 1], {})
                if w is not None:
                    recs.append((str(prices.index[i].date()), w))
            outs.append(recs)
        assert outs[0] == outs[1]


def test_trace_json_round_trip():
    prices, opens = _market()
    trace, _ = run_primary(prices, opens, static_60_40(prices.index[0]),
                           initial_capital=100_000.0, costs=Costs(0, 0, 0))
    data = json.loads(trace.to_json())
    # 六级齐全且可 JSON 往返
    for level in ("signals", "fills", "trades", "balances", "equity", "metrics"):
        assert level in data
    assert data["metadata"]["engine"] == "primary"
    # 权重 dict 序列化后语义不变
    assert data["signals"][0]["target_weights"] == {"510300": 0.6, "511010": 0.4}
    assert data["metrics"]["CAGR"] == pytest.approx(trace.metrics["CAGR"])


def test_ledger_conservation_zero_and_default_cost():
    prices, opens = _market()
    for costs in (Costs(0, 0, 0), Costs.defaults()):
        trace, bt = run_primary(prices, opens, static_60_40(prices.index[0]),
                                initial_capital=50_000.0, costs=costs)
        # run_primary 内部已强制 1e-8 守恒；这里再独立验证一次
        value = (trace.holdings * prices).sum(axis=1)
        total = trace.balances["cash"] + value
        assert (total - trace.equity).abs().max() < 1e-8
        # 零费率下总成本为 0
        if costs.commission == 0 and costs.slippage == 0:
            assert trace.metadata["total_cost"] == 0


def test_source_id_unchanged():
    # 主引擎零侵入约束：cross_validation 新增模块不得改变预注册身份
    assert source_id() == "362f2c6ded6b08e7ed866d499ab9b10b08696f466ff86f00cea90c7060f25990"


def test_buy_and_hold_signal_once():
    prices, opens = _market()
    trace, _ = run_primary(prices, opens, buy_and_hold_510300(prices.index[0]),
                           initial_capital=10_000.0, costs=Costs(0, 0, 0))
    assert len(trace.signals) == 1
    assert trace.signals.iloc[0]["target_weights"] == {"510300": 1.0}
