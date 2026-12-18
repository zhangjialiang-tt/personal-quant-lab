import json
from pathlib import Path

import pandas as pd
import pytest

from quant_lab.market_data import snapshot
from quant_lab.cross_validation import alphapilot_data as alpha
from quant_lab.cross_validation.matrix import run_matrix

pytest.importorskip('apilot')


@pytest.fixture
def sources(tmp_path, monkeypatch):
    days = pd.date_range('2024-01-08', periods=4, name='trade_date')
    df = pd.DataFrame({k: [10.,11.,12.,9.] for k in alpha.COLUMNS}, index=days)
    monkeypatch.setattr(snapshot, 'fetch_etf', lambda *a, **kw: df.copy())
    ak = snapshot.freeze(tmp_path/'ak')
    for s in alpha.SYMBOLS:
        df.to_csv(tmp_path/f'{s}.csv')
        (tmp_path/f'{s}_actions.csv').write_text('ex_date,cash_div,split_ratio\n')
    (tmp_path/'coverage.json').write_text(json.dumps(dict(actions_complete=list(alpha.SYMBOLS))))
    return ak, alpha.freeze(tmp_path, tmp_path/'alpha')


def test_matrix_cli(sources, capsys):
    ak, other = sources
    from quant_lab.commands.cross_validate import main
    main(['matrix', '--snapshot', str(ak), '--alpha-snapshot', str(other)])
    out = capsys.readouterr().out
    assert 'A-C buy_and_hold_510300 pass' in out
    md = Path('reports/matrix_all_default.md').read_text(encoding='utf-8')
    assert '数据差异（AkShare vs AlphaPilot）' in md and 'phase2' in md
    assert json.loads(Path('reports/matrix_all_default.json').read_text(encoding='utf-8'))['phase2'] == 'admitted'


def test_matrix(sources):
    ak, other = sources
    result = run_matrix(ak, matrix=True, alpha_snapshot=other)
    assert result['phase2'] == 'admitted'
    assert set(result['comparisons']) == {'A-B', 'A-C', 'B-D', 'C-D'}
    for group in result['comparisons'].values():
        assert len(group) == 3 and all(x['verdict'] != 'fail' for x in group.values())
    assert result['data_diff']['510300']['max_abs']['close'] == 0
    result = run_matrix(ak, matrix=True)
    assert result['phase2'] == 'not_admitted'
    assert 'skipped' in result['cells']['C'] and 'skipped' in result['cells']['D']
    assert all(result['comparisons'][k]['skipped'] for k in ('A-C', 'B-D', 'C-D'))
