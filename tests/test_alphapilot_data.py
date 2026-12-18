import json

import pytest

from quant_lab.cross_validation import alphapilot_data as alpha


def export(folder):
    for symbol in alpha.SYMBOLS:
        (folder/f'{symbol}.csv').write_text('trade_date,open,high,low,close,volume,amount\n'
            '2024-01-08,10,10,10,10,100,1000\n2024-01-09,9,9,9,9,100,900\n'
            '2024-01-10,4.5,4.5,4.5,4.5,200,900\n', encoding='utf-8')
        (folder/f'{symbol}_actions.csv').write_text('ex_date,cash_div,split_ratio\n'
            '2024-01-09,1,1\n2024-01-10,0,2\n', encoding='utf-8')
    (folder/'coverage.json').write_text(json.dumps(dict(actions_complete=list(alpha.SYMBOLS))))
    (folder/'DATA_CHANGELOG.md').write_text('2024-01-09 correction')


@pytest.mark.parametrize('file', ['510300.csv', 'manifest.json'])
def test_freeze(tmp_path, monkeypatch, file):
    monkeypatch.chdir(tmp_path)
    export(tmp_path)
    orig = tmp_path/'data/snapshots'
    orig.mkdir(parents=True)
    (orig/'original').write_bytes(b'unchanged')
    path = alpha.freeze(tmp_path, auxiliary_checks=['dividend'])
    meta, frames = alpha.read(path)
    assert path.parent.name == 'snapshots_alphapilot'
    assert '折溢价' in meta['auxiliary_checks']['caveat']
    assert frames['510300'].close.tolist() == pytest.approx([10., 10., 10.])
    assert list(orig.iterdir()) == [orig/'original'] and (orig/'original').read_bytes() == b'unchanged'
    (path/file).write_text('{}')
    with pytest.raises(ValueError, match='校验失败'):
        alpha.read(path)


def test_gate(tmp_path):
    assert '官方' in alpha.gate(tmp_path/'absent')['errors'][0]
    export(tmp_path)
    report = alpha.gate(tmp_path)
    assert report['status'] == 'admitted' and report['upstream_status'] == 'unverified'
    assert report['changelog_dates'] == ['2024-01-09']
    assert alpha.gate(tmp_path, start='2020-01-01')['status'] == 'blocked'
    (tmp_path/'510300_actions.csv').unlink()
    assert alpha.gate(tmp_path)['status'] == 'blocked'
    (tmp_path/'511010.csv').unlink()
    assert alpha.gate(tmp_path)['missing_symbols'] == ['511010']
