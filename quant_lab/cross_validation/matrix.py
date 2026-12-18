"""对相同输入运行独立引擎，按单一变量比较。"""
from importlib.metadata import version

from quant_lab import config
from quant_lab.engine.backtester import Costs
from quant_lab.research import source_id
from quant_lab.market_data import snapshot as ak
from quant_lab.market_data.fetch import load_aligned
from . import alphapilot_data as alpha
from .apilot_adapter import run_apilot
from .primary_adapter import run_primary
from .comparator import compare
from .strategies import STRATEGY_NAMES, build_strategy


def _data_diff(left, right):
    result = {}
    for t, a in left.items():
        b = right[t]
        common = a.index.intersection(b.index)
        x, y = a.loc[common, alpha.COLUMNS], b.loc[common, alpha.COLUMNS]
        rx, ry = x.close.pct_change(), y.close.pct_change()
        corr = rx.corr(ry) if rx.std() > 0 and ry.std() > 0 else None
        result[t] = dict(only_akshare=list(map(str, a.index.difference(b.index).date)),
                         only_alphapilot=list(map(str, b.index.difference(a.index).date)),
                         max_abs=(x-y).abs().max().to_dict(), return_correlation=corr,
                         return_diff_quantiles=(rx-ry).abs().quantile([.5,.95,1.]).to_dict())
    return result


def run_matrix(snapshot, strategy=None, zero_cost=False, *, matrix=False, alpha_snapshot=None):
    sid, raw = ak.read(snapshot)
    prices, opens, tradable, _ = load_aligned(frames=raw)
    inputs = {'A': (prices, opens, tradable)}
    extra = {}
    reason = '未提供已准入的 AlphaPilot 快照，需要官方本地导出'
    if matrix and alpha_snapshot and alpha_snapshot.exists():
        meta, frames = alpha.read(alpha_snapshot)
        extra['admission_gate'] = meta['admission_gate']
        extra['alpha_snapshot_id'] = alpha_snapshot.name
        extra['auxiliary_checks'] = meta.get('auxiliary_checks', {})
        first, last = prices.index[0], prices.index[-1]
        other = load_aligned(frames=frames)[0]
        if meta['admission_gate']['status'] != 'admitted':
            reason = 'AlphaPilot 未通过准入'
        elif other.index[0] > first or other.index[-1] < last or len(other.index.intersection(prices.index)) < 2:
            reason = 'AlphaPilot 未覆盖目标区间'
        else:
            extra['data_diff'] = _data_diff(raw, frames)
            inputs['C'] = load_aligned(frames={t: df.loc[first:last] for t, df in frames.items()})[:3]
    costs = Costs(0, 0, 0) if zero_cost else Costs.defaults()
    names = [strategy] if strategy else STRATEGY_NAMES
    cells = {}
    for key, (prices, opens, tradable) in inputs.items():
        for name in names:
            for cell, run in zip('AB' if key == 'A' else 'CD', (run_primary, run_apilot)):
                cells.setdefault(cell, {})[name], _ = run(
                    prices, opens, build_strategy(name, prices.index[0]),
                    initial_capital=config.INITIAL_CAPITAL, costs=costs, tradable=tradable)
    summaries = {k: {name: _summary(t) for name, t in group.items()} for k, group in cells.items()}
    pairs = {'A-B': _pair(cells['A'], cells['B'], zero_cost)}
    if matrix:
        extra['phase2'] = 'admitted' if 'C' in cells else 'not_admitted'
        extra['attribution'] = {'engine': ['A-B', 'C-D'], 'data': ['A-C', 'B-D']}
        for k in 'CD':
            summaries.setdefault(k, dict(skipped=reason))
        for a, b in ('AC', 'BD', 'CD'):
            pairs[f'{a}-{b}'] = _pair(cells[a], cells[b], zero_cost) if b in cells else dict(skipped=reason)
    return dict(snapshot_id=sid, versions=dict(primary=source_id(), apilot=version('apilot')),
                costs=vars(costs), initial_capital=config.INITIAL_CAPITAL,
                cells=summaries, comparisons=pairs, **extra)


def _summary(trace):
    return dict(metrics=trace.to_dict()['metrics'], net_return=float(trace.equity.iloc[-1]/trace.equity.iloc[0]-1),
                min_cash=float(trace.balances.cash.min()), sessions=len(trace.equity))


def _pair(left, right, zero_cost):
    def excess(group):
        trend, static = group['trend_126'].equity, group['static_60_40'].equity
        return float(trend.iloc[-1]/trend.iloc[0] - static.iloc[-1]/static.iloc[0])
    results = {}
    for name in left:
        delta = (None, None)
        if name == 'trend_126' and 'static_60_40' in left:
            delta = excess(left), excess(right)
        results[name] = compare(left[name], right[name], delta, zero_cost=zero_cost)
    return results
