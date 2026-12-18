"""逐日回测：收盘决策、下一交易日开盘模拟成交，不将复权价格当实盘报价。"""
from dataclasses import dataclass
import math

import pandas as pd

from quant_lab import config

LEDGER_FIELDS = (
    "signal_date", "execution_date", "ticker", "side", "status", "reason",
    "quantity", "reference_open", "simulated_fill", "notional",
    "commission", "slippage", "total_cost", "cash_after",
)


@dataclass(frozen=True)
class Costs:
    commission: float
    minimum: float
    slippage: float

    @classmethod
    def defaults(cls):
        return cls(config.COMMISSION_RATE, config.COMMISSION_MIN, config.SLIPPAGE_RATE)

    def __post_init__(self):
        if not all(math.isfinite(x) and x >= 0 for x in
                   (self.commission, self.minimum, self.slippage)) or self.slippage >= 1:
            raise ValueError("无效交易成本")

    def fees(self, amount):
        return max(amount * self.commission, self.minimum), amount * self.slippage

    def affordable_notional(self, budget):
        # 净买入名义金额：同时满足最低和比例佣金两种约束。
        return max(0.0, min(
            (budget - self.minimum) / (1 + self.slippage),
            budget / (1 + self.commission + self.slippage),
        ))


class Backtester:
    def __init__(self, prices, opens, weights_fn, *, costs=None, start=None, tradable=None):
        if prices.empty or not prices.index.is_unique or not prices.index.is_monotonic_increasing:
            raise ValueError("收盘价必须有非空且唯一、递增的日期索引")
        if not prices.columns.is_unique:
            raise ValueError("标的列必须唯一")
        if not prices.map(self._valid_price).to_numpy().all():
            raise ValueError("收盘价含空值或非正价格，无法可靠估值")
        self.prices = prices
        self.opens = opens.reindex(index=prices.index, columns=prices.columns)
        self.tradable = (tradable.reindex(index=prices.index, columns=prices.columns).eq(True)
                         if tradable is not None else None)
        self.weights_fn = weights_fn
        self.costs = costs or Costs.defaults()
        self.start = pd.Timestamp(start) if start is not None else prices.index[0]
        self.ledger = []
        self.weights = pd.DataFrame()

    @staticmethod
    def _valid_price(x):
        return pd.notna(x) and math.isfinite(x) and x > 0

    def _target(self, weights):
        target = {t: float(w) for t, w in weights.items()}
        if (set(target) - set(self.prices.columns)
                or any(not math.isfinite(w) or w < 0 for w in target.values())
                or sum(target.values()) > 1 + 1e-10):
            raise ValueError("目标权重必须为已知标的、非负且总和不超过 100%")
        return target

    def _record(self, signal, day, cash, **fields):
        row = dict.fromkeys(LEDGER_FIELDS)
        row.update(signal_date=signal, execution_date=day, cash_after=cash, **fields)
        self.ledger.append(row)

    def run(self, initial_capital=None):
        init = config.INITIAL_CAPITAL if initial_capital is None else float(initial_capital)
        if not math.isfinite(init) or init <= 0 or self.start > self.prices.index[-1]:
            raise ValueError("初始资金或起始日期无效")
        self.ledger = []
        tickers = list(self.prices.columns)
        cash = init
        shares = {t: 0.0 for t in tickers}
        pending = None
        equity, exposures = {}, {}
        total_cost, count = 0.0, 0

        for i, date in enumerate(self.prices.index):
            if date < self.start:
                continue  # 可作信号历史，但不允许在评估起点前建仓
            close = self.prices.iloc[i]
            if pending is not None:
                signal, target = pending
                op = self.opens.iloc[i]
                relevant = [t for t in tickers if shares[t] > 0 or target.get(t, 0) > 0]
                invalid = [t for t in relevant if not self._valid_price(op[t])]
                blocked = [t for t in relevant if self.tradable is not None
                           and not self.tradable.iloc[i][t]]
                if invalid or blocked:
                    reason = "; ".join(filter(None, (
                        "缺失/无效开盘价:" + ",".join(invalid) if invalid else "",
                        "不可交易:" + ",".join(blocked) if blocked else "",
                    )))
                    self._record(signal, date, cash, status="skipped", reason=reason)
                else:
                    # 开盘估值和订单大小只使用开盘价，不能偷看当天收盘。
                    vals = {t: shares[t] * op[t] for t in relevant}
                    value = cash + sum(vals.values())
                    diffs = {t: value * target.get(t, 0) - vals[t] for t in relevant}
                    traded = False
                    for t, diff in diffs.items():
                        if diff >= -1:
                            continue
                        amount = min(-diff, vals[t])
                        comm, slip = self.costs.fees(amount)
                        if amount <= comm + slip:
                            self._record(signal, date, cash, ticker=t, side="sell",
                                         status="skipped", reason="卖出额不覆盖成本")
                            continue
                        qty = amount / op[t]
                        shares[t] = max(0.0, shares[t] - qty)
                        cash += amount - comm - slip
                        total_cost += comm + slip
                        traded = True
                        self._record(signal, date, cash, ticker=t, side="sell", status="filled",
                                     quantity=qty, reference_open=op[t],
                                     simulated_fill=op[t] * (1-self.costs.slippage),
                                     notional=amount, commission=comm,
                                     slippage=slip, total_cost=comm+slip)
                    buys = {t: d for t, d in diffs.items() if d > 1}
                    demand = sum(buys.values())
                    pool = cash
                    for t, diff in buys.items():
                        # 同批买单按比例分现金，不因遍历顺序而让最后一只买不到。
                        amount = min(diff, self.costs.affordable_notional(
                            min(cash, pool * diff / demand)))
                        if amount <= 1:
                            self._record(signal, date, cash, ticker=t, side="buy",
                                         status="skipped", reason="现金不足或低于最小模拟金额")
                            continue
                        comm, slip = self.costs.fees(amount)
                        qty = amount / op[t]
                        shares[t] += qty
                        cash = max(0.0, cash - amount - comm - slip)
                        total_cost += comm + slip
                        traded = True
                        self._record(signal, date, cash, ticker=t, side="buy",
                                     status="partial" if amount < diff-1e-6 else "filled",
                                     reason="现金与费用约束" if amount < diff-1e-6 else None,
                                     quantity=qty, reference_open=op[t],
                                     simulated_fill=op[t]*(1+self.costs.slippage),
                                     notional=amount, commission=comm,
                                     slippage=slip, total_cost=comm+slip)
                    count += traded
                    if not any(abs(d) > 1 for d in diffs.values()):
                        self._record(signal, date, cash, status="skipped", reason="偏差低于最小模拟金额")
                pending = None

            vals = {t: shares[t] * close[t] for t in tickers}
            equity[date] = value = cash + sum(vals.values())
            exposures[date] = current = {t: vals[t] / value for t in tickers}
            weights = self.weights_fn(i, self.prices.iloc[:i+1], current)
            if weights is not None:
                target = self._target(weights)
                if any(abs(current[t] - target.get(t, 0)) > 1e-6 for t in tickers):
                    pending = date, target
        if pending is not None:
            self._record(pending[0], None, cash, status="pending", reason="样本内无下一交易日")
        self.weights = pd.DataFrame.from_dict(exposures, orient="index")
        return pd.Series(equity, dtype=float), total_cost, count


def buy_and_hold(prices, opens, ticker, initial_capital=None, **kwargs):
    """同静态组合一样，评估起点收盘产生信号，次日开盘入场。"""
    start = pd.Timestamp(kwargs.get("start") or prices.index[0])
    entry = prices.index[prices.index >= start][0]
    bt = Backtester(prices, opens, lambda i, p, w: {ticker: 1.0}
                    if p.index[-1] == entry else None, **kwargs)
    eq, cost, _ = bt.run(initial_capital)
    return eq, cost, 0
