"""用开盘执行槽和收盘估值槽驱动 apilot，适配器只做预算和观察。"""
import importlib
import math
from datetime import timedelta
from types import SimpleNamespace

import pandas as pd

from quant_lab.cross_validation.trace import FILL_FIELDS, SIGNAL_FIELDS, TRADE_FIELDS, NormalizedTrace
from quant_lab.engine.backtester import Costs


class ApilotNotInstalledError(RuntimeError):
    pass


def _load_apilot():
    try:
        return importlib.import_module('apilot')
    except ImportError as exc:
        raise ApilotNotInstalledError(
            r'apilot 未安装，请执行 uv pip install --python C:\Users\zhangjl\.venv_money\Scripts\python.exe -r requirements-validation.txt'
        ) from exc


def _budget(target, values, cash, rate, threshold, date, events):
    equity = cash + sum(values.values())
    desired = {t: equity * target.get(t, 0.) for t in values}
    buys = {}
    for t, old in values.items():
        delta = desired[t] - old
        if 1 < abs(delta) <= threshold:
            events.append(dict(date=str(date.date()), ticker=t, notional=abs(delta),
                               reason='DECLARED_MIN_NOTIONAL_BOUNDARY'))
        if delta < 0:
            # apilot 对全平豁免门槛，部分减仓不足门槛时不能预支回款。
            if desired[t] == 0 or -delta >= threshold:
                cash += -delta * (1 - rate)
            else:
                desired[t] = old
        elif delta > 1:
            buys[t] = delta
        else:
            desired[t] = old
    if buys:
        scale = min(1., max(cash, 0.) / ((1 + rate) * sum(buys.values())))
        for t, demand in buys.items():
            amount = demand * scale
            if 1 < amount <= threshold < demand:
                events.append(dict(date=str(date.date()), ticker=t, notional=amount,
                                   reason='DECLARED_MIN_NOTIONAL_BOUNDARY'))
            desired[t] = values[t] + amount
    return {t: v / equity for t, v in desired.items()}


def run_apilot(prices, opens, weights_fn, *, initial_capital, costs=None,
               start=None, tradable=None):
    _load_apilot()
    import polars as pl
    from apilot.datafeed.bars import Bars
    from apilot.strategies.backtest import BacktestEngine
    from apilot.strategies.engine import MIN_ORDER_NOTIONAL, MarketGrid
    from apilot.strategies.strategy import Strategy

    costs = costs or Costs.defaults()
    if costs.minimum:
        raise ValueError('apilot 不支持最低佣金')
    rate = costs.commission + costs.slippage
    ids = {t: f'{t}-CNY-SPOT' for t in prices.columns}
    dates = prices.loc[start:].index
    rows = []
    for d in dates:
        for offset, frame in ((570, opens), (900, prices)):
            dt = (d + timedelta(minutes=offset)).to_pydatetime()
            for t, iid in ids.items():
                px = float(frame.at[d, t])
                if not math.isfinite(px) or px <= 0:
                    if frame is prices:
                        raise ValueError(f'无效收盘价 {d} {t}')
                    # 无效开盘禁止成交，网格仅用上一收盘价占位。
                    px = float(prices[t].iloc[max(0, prices.index.get_loc(d)-1)])
                rows.append(dict(datetime=dt, instrument_id=iid, open=px, high=px,
                                 low=px, close=px, volume=1., funding_rate=0.,
                                 binance_funding_rate=0.))
    bars = Bars(pl.DataFrame(rows), {}, leverage=dict.fromkeys(ids.values(), 1))
    # 内置 Interval 最小 1h，MarketGrid 只需 step 和 value 检查时间对齐。
    grid = MarketGrid(bars, list(ids.values()), SimpleNamespace(
        step=timedelta(minutes=30), value='30m'), factors={})
    signals, fills, trades, balances, holdings, events, orders = [], [], [], [], [], [], []
    pending = {}

    class Adapter(Strategy):
        def on_data(self, bars):
            dt = next(iter(bars.values())).datetime
            d = dates[dates.get_loc(pd.Timestamp(dt.date()))]
            pos = {t: engine.positions.get(iid, 0.) for t, iid in ids.items()}
            if dt.hour == 15:
                balances.append(engine.cash)
                holdings.append(pos)
                vals = {t: q * prices.at[d, t] for t, q in pos.items()}
                nav = engine.cash + sum(vals.values())
                current = {t: v / nav for t, v in vals.items()}
                i = prices.index.get_loc(d)
                target = weights_fn(i, prices.iloc[:i+1], current)
                if target is not None:
                    if not set(target) <= ids.keys() or any(not math.isfinite(w) or w < 0 for w in target.values()) or sum(target.values()) > 1 + 1e-9:
                        raise ValueError('仅支持无杠杆现货多头')
                    signals.append((d, dict(target)))
                    if any(abs(current[t] - target.get(t, 0)) > 1e-6 for t in ids):
                        pending[d] = dict(target)
                return
            j = dates.get_loc(d)
            if not j or dates[j-1] not in pending:
                return
            prev = dates[j-1]
            target = pending[prev]
            relevant = [t for t in ids if pos[t] or target.get(t)]
            if any(not math.isfinite(opens.at[d, t]) or opens.at[d, t] <= 0 or
                   (tradable is not None and not tradable.at[d, t]) for t in relevant):
                fills.append((prev, d, None, None, 'skipped', None, None, '不可交易或无效开盘价'))
                return
            vals = {t: q * opens.at[d, t] if q else 0. for t, q in pos.items()}
            weights = _budget(target, vals, engine.cash, rate, MIN_ORDER_NOTIONAL, d, events)
            orders.append(dict(date=str(d.date()), weights=weights))
            self.rebalance({ids[t]: w for t, w in weights.items()})

    engine = BacktestEngine(grid, Adapter, start=grid.dts[0], capital=initial_capital,
                            size=1e-12, friction_rate=rate)
    engine.run()
    for trade in engine.trades:
        d = pd.Timestamp(trade.datetime.date())
        t = trade.instrument_id.split('-')[0]
        side, px, qty = trade.side.value, float(trade.price), float(trade.quantity)
        fills.append((dates[dates.get_loc(d)-1], d, t, side, 'filled', px, px, None))
        trades.append((d, t, side, qty, qty * px * rate))
    if dates[-1] in pending:
        fills.append((dates[-1], None, None, None, 'pending', None, None, '样本内无下一交易日'))
    daily = engine.daily_df
    if daily['date'].to_list() != list(dates.date):
        raise ValueError('apilot 交易日不匹配')
    equity = pd.Series(daily['balance'].to_list(), index=dates)
    cash = pd.Series(balances, index=dates)
    shares = pd.DataFrame(holdings, index=dates)
    if cash.min() < -1e-8 or ((shares * prices.loc[dates]).sum(axis=1) + cash - equity).abs().max() >= 1e-8:
        raise ValueError(f'apilot 现金透支或资产不守恒，最低现金 {cash.min()}')
    trace = NormalizedTrace(
        pd.DataFrame(signals, columns=SIGNAL_FIELDS),
        pd.DataFrame(fills, columns=FILL_FIELDS).sort_values('signal_date'),
        pd.DataFrame(trades, columns=TRADE_FIELDS), cash.to_frame('cash'), shares, equity,
        NormalizedTrace.summary_metrics(equity, -engine.fee_pnl, len({r[0] for r in trades})),
        dict(engine='apilot', friction_rate=rate, boundary_events=events, orders=orders))
    trace.validate()
    return trace, engine
