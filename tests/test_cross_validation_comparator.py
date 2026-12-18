from copy import deepcopy
import json

import pandas as pd

from quant_lab.cross_validation.comparator import compare
from quant_lab.cross_validation.primary_adapter import run_primary
from quant_lab.cross_validation.strategies import static_60_40


def sample():
    prices = pd.DataFrame({'510300': [4., 4.2, 4.1], '511010': [100., 100., 102.]},
                          index=pd.date_range('2024-01-08', periods=3))
    return run_primary(prices, prices, static_60_40(prices.index[0]), initial_capital=100000)[0]


def test_report(tmp_path):
    from quant_lab.cross_validation.report import write_report
    a = sample()
    path = write_report(tmp_path, 'check', dict(snapshot_id='abc', versions={'primary': '1'},
                        comparisons={'A-B': {'static_60_40': compare(a, a)}}))
    data = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    assert data['snapshot_id'] == 'abc' and data['tolerances'] and data['versions']
    assert len(data['comparisons']['A-B']['static_60_40']['levels']) == 6
    text = path.with_suffix('.md').read_text(encoding='utf-8')
    assert '不能证明未来样本外盈利' in text and 'static_60_40' in text


def test_cancellation():
    a = sample()
    b = deepcopy(a)
    assert compare(a, b)['verdict'] == 'pass'
    b.trades.loc[0, 'quantity'] += 2
    b.balances.iloc[1, 0] -= 8.4
    b.holdings.iloc[1, 0] += 2
    result = compare(a, b)
    assert result['verdict'] == 'fail'
    assert result['levels']['metrics']['verdict'] == 'pass'
    for key in ['trades', 'balances']:
        row = result['levels'][key]
        assert row['verdict'] == 'fail'
        assert row['first_failure']['date'] == '2024-01-09'
        assert row['max_abs'] >= 2


def test_slippage_is_not_a_blanket_exemption():
    a = sample()
    b = deepcopy(a)
    b.metadata['slippage'] = 0
    b.fills['fill_price'] = b.fills.reference_open
    assert compare(a, b)['verdict'] == 'pass_with_declared_diff'
    b.fills.loc[0, 'fill_price'] += .001
    assert compare(a, b)['verdict'] == 'fail'
