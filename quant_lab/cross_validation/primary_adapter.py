"""自研引擎只读六级轨迹适配器：零侵入旁路重建，不改 backtester.py。

流程：
1. 用透明包装器包住 weights_fn，只读记录每次信号 (signal_date, target_weights)；
2. 原样执行 Backtester.run(initial_capital)；
3. 从 initial_capital 与 bt.ledger 确定性重建逐日收盘现金与持股，
   并强制校验 |cash + Σ shares×close − equity| < 1e-8。
"""
import math

import pandas as pd

from quant_lab.cross_validation.trace import FILL_FIELDS, NormalizedTrace
from quant_lab.engine.backtester import Backtester

_CONSERVATION_TOL = 1e-8


class _SignalRecorder:
    """透明包装 weights_fn：只读记录信号，不改变任何行为。"""

    def __init__(self, weights_fn):
        self._fn = weights_fn
        self.signals: list[tuple[pd.Timestamp, dict]] = []

    def __call__(self, i, prices, current_weights):
        w = self._fn(i, prices, current_weights)
        if w is not None:
            self.signals.append((prices.index[-1], {t: float(v) for t, v in w.items()}))
        return w


def run_primary(prices, opens, weights_fn, *, initial_capital, costs=None,
                start=None, tradable=None) -> tuple[NormalizedTrace, Backtester]:
    """运行自研引擎并重建六级轨迹；不修改 Backtester 任何行为或返回值。"""
    recorder = _SignalRecorder(weights_fn)
    bt = Backtester(prices, opens, recorder, costs=costs, start=start, tradable=tradable)
    equity, total_cost, rebalance_count = bt.run(initial_capital)

    prices = prices.loc[equity.index]
    cash_series, holdings_df = _replay_ledger(bt.ledger, prices, initial_capital)
    _check_conservation(cash_series, holdings_df, prices, equity)

    trades = bt.ledger_rows() if hasattr(bt, "ledger_rows") else _filled_rows(bt.ledger)
    trades_df = pd.DataFrame(trades, columns=("execution_date", "ticker", "side",
                                              "quantity", "total_cost"))
    fills_df = pd.DataFrame(_fill_rows(bt.ledger), columns=FILL_FIELDS)

    signals = pd.DataFrame(
        [{"signal_date": d, "target_weights": w} for d, w in recorder.signals],
        columns=("signal_date", "target_weights"),
    )

    trace = NormalizedTrace(
        signals=signals,
        fills=fills_df,
        trades=trades_df,
        balances=pd.DataFrame({"cash": cash_series}),
        holdings=holdings_df,
        equity=equity,
        metrics=NormalizedTrace.summary_metrics(equity, total_cost, rebalance_count),
        metadata={"engine": "primary", "slippage": bt.costs.slippage, "total_cost": total_cost,
                  "rebalance_count": rebalance_count},
    )
    trace.validate()
    return trace, bt


def _filled_rows(ledger):
    """只取已成交记录的 Level 3 字段。"""
    rows = []
    for r in ledger:
        if r["status"] in ("filled", "partial") and r["quantity"]:
            rows.append((r["execution_date"], r["ticker"], r["side"],
                         float(r["quantity"]), float(r["total_cost"])))
    return rows


def _fill_rows(ledger):
    rows = []
    for r in ledger:
        rows.append({
            "signal_date": r["signal_date"],
            "execution_date": r["execution_date"],
            "ticker": r["ticker"],
            "side": r["side"],
            "status": r["status"],
            "reference_open": r["reference_open"],
            "fill_price": (r["simulated_fill"] if r["status"] in ("filled", "partial")
                           else None),
            "reason": r["reason"],
        })
    return rows


def _replay_ledger(ledger, prices, initial_capital):
    """从逐笔流水确定性重建每日收盘现金与持股。"""
    fills = [r for r in ledger if r["status"] in ("filled", "partial")
             and r["execution_date"] is not None]
    cash = float(initial_capital)
    shares = {t: 0.0 for t in prices.columns}
    cash_series, rows = {}, {}
    idx = 0
    for date in prices.index:
        while idx < len(fills) and fills[idx]["execution_date"] == date:
            r = fills[idx]
            qty = float(r["quantity"])
            if r["side"] == "buy":
                shares[r["ticker"]] += qty
                cash -= float(r["notional"]) + float(r["total_cost"])
            else:
                shares[r["ticker"]] = max(0.0, shares[r["ticker"]] - qty)
                cash += float(r["notional"]) - float(r["total_cost"])
            idx += 1
        cash_series[date] = cash
        rows[date] = {t: shares[t] for t in prices.columns}
    if idx != len(fills):
        raise ValueError("流水中有未落入交易日索引的成交记录")
    return pd.Series(cash_series, dtype=float), pd.DataFrame.from_dict(
        rows, orient="index")[list(prices.columns)]


def _check_conservation(cash, holdings, prices, equity):
    """逐日守恒断言：cash + Σ shares×close == equity（1e-8）。"""
    value = (holdings * prices).sum(axis=1)
    total = cash + value
    diff = (total - equity).abs().max()
    if not math.isfinite(diff) or diff >= _CONSERVATION_TOL:
        raise ValueError(f"旁路重建守恒校验失败：最大偏差 {diff}")
