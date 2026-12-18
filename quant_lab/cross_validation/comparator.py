"""逐项对齐，汇总指标不得抵消逐日差异。"""
import math

import pandas as pd

from quant_lab.engine.metrics import all_metrics

TOLERANCES = dict(weights_abs=1e-9, price_abs=1e-9, quantity_rel=1e-7,
                  cost_abs=1e-8, balance_abs=1e-7, equity_rel=1e-9, metrics_abs=1e-8,
                  fee_budget='r=commission+slippage，买入上限=可用现金/(1+r)，线性费用公式差为零',
                  fill='自研模拟价含滑点，apilot 按开盘价成交并单独扣综合费用',
                  threshold='(1,10] 记录边界事件，不自动豁免后续偏差')
LEVELS = ('signals', 'fills', 'trades', 'balances', 'equity', 'metrics')


def _metrics(trace):
    return all_metrics(trace.equity, trace.metrics['TotalCost'], trace.metrics['RebalanceCount'])


def _items(trace, excess):
    for d, weights in trace.signals.itertuples(index=False, name=None):
        for ticker, weight in weights.items():
            yield 'signals', d, ticker, weight, 1e-9, 0
    for r in trace.fills.itertuples():
        key = f'{r.signal_date.date()}/{r.ticker}/{r.side}'
        if r.status not in ('partial', 'filled'):
            yield 'fills', r.signal_date, key, (r.status, str(r.execution_date)), 0, 0
            continue
        yield 'fills', r.execution_date, key+'/open', r.reference_open, 1e-9, 0
        slip = trace.metadata.get('slippage', 0.) * (1 if r.side == 'buy' else -1)
        yield 'fills', r.execution_date, key+'/fill', (r.fill_price, r.reference_open*(1+slip)), 1e-9, 0
    for r in trace.trades.itertuples():
        key = f'{r.ticker}/{r.side}'
        yield 'trades', r.execution_date, key+'/quantity', r.quantity, 0, 1e-7
        yield 'trades', r.execution_date, key+'/cost', r.total_cost, 1e-8, 0
    for frame in (trace.balances, trace.holdings):
        for col in frame:
            for d, value in frame[col].items():
                yield 'balances', d, col, value, 1e-7, 0
    for d, value in trace.equity.items():
        yield 'equity', d, 'equity', value, 0, 1e-9
    metrics = _metrics(trace)
    if excess is not None:
        metrics['TrendExcessReturn'] = excess
    for k, v in metrics.items():
        yield 'metrics', trace.equity.index[-1], k, v, 1e-8, 0


def _index(trace, excess):
    result = {}
    for level, date, key, value, atol, rtol in _items(trace, excess):
        index = (str(pd.Timestamp(date).date()), level, key)
        if index in result:
            raise ValueError(f'重复轨迹项 {index}')
        result[index] = value, atol, rtol
    return result


def compare(left, right, excess=(None, None), *, zero_cost=False):
    a, b = _index(left, excess[0]), _index(right, excess[1])
    levels = {k: dict(verdict='pass', max_abs=0., max_rel=0., first_divergence=None) for k in LEVELS}
    for idx in sorted(a.keys() | b.keys()):
        date, level, field = idx
        row = levels[level]
        x, atol, rtol = a.get(idx, (None, 0, 0))
        y = b.get(idx, (None,))[0]
        declared = False
        error = relative = None
        if idx not in a or idx not in b:
            ok = False
        elif field.endswith('/fill'):
            (x, expected_x), (y, expected_y) = x, y
            ok = abs(x-expected_x) <= atol and abs(y-expected_y) <= atol
            declared = ok and abs(x-y) > atol and not zero_cost
            ok = ok and (declared or abs(x-y) <= atol)
        elif isinstance(x, (int, float)) and isinstance(y, (int, float)):
            ok = math.isclose(x, y, abs_tol=atol, rel_tol=rtol)
            if level == 'metrics' and math.isnan(x) and math.isnan(y):
                ok = True
            if zero_cost and (field.endswith('/cost') or field == 'TotalCost'):
                ok = x == y == 0
        else:
            ok = x == y
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(x-y):
            error = abs(float(x-y))
            relative = error / max(abs(x), abs(y), 1e-30)
            row['max_abs'] = max(row['max_abs'], error)
            row['max_rel'] = max(row['max_rel'], relative)
        if not ok or declared:
            if not ok and row['verdict'] != 'fail':
                row['verdict'] = 'fail'
                row['first_failure'] = dict(date=date, field=field, left=str(x), right=str(y), error=error)
            elif declared and row['verdict'] == 'pass':
                row.update(verdict='pass_with_declared_diff', reason=TOLERANCES['fill'])
            if not row['first_divergence']:
                row['first_divergence'] = dict(date=date, field=field, left=str(x), right=str(y), error=error)
    verdicts = {v['verdict'] for v in levels.values()}
    verdict = 'fail' if 'fail' in verdicts else 'pass_with_declared_diff' if 'pass_with_declared_diff' in verdicts else 'pass'
    return dict(verdict=verdict, levels=levels, excess_return=excess,
                boundary_events=[t.metadata.get('boundary_events', []) for t in (left, right)])
