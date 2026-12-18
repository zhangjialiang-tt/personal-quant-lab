"""仅接收官方导出的本地副本。每只 ETF 需要 <代码>.csv 和 <代码>_actions.csv。

行情列 trade_date,open,high,low,close,volume,amount，事件列 ex_date,cash_div,split_ratio。
coverage.json 的 actions_complete 为已核实全历史事件的代码列表，upstream_status
和 evidence 记录独立性证据。无事件也须保留事件表头及覆盖声明。
"""
import io
import json
from pathlib import Path
import re
import tempfile

import numpy as np
import pandas as pd

from quant_lab.market_data.snapshot import canonical, digest, dump

SYMBOLS = ('510300', '511010')
COLUMNS = ['open', 'high', 'low', 'close', 'volume', 'amount']


def _csv(body, key, cols):
    df = pd.read_csv(io.BytesIO(body), index_col=key)[cols].astype(float)
    df.index = pd.to_datetime(df.index.astype(str), format='%Y-%m-%d')
    if df.index.hasnans or not df.index.is_unique or not np.isfinite(df.values).all():
        raise ValueError('无效日期、重复日期或字段缺失')
    return df.sort_index()


def _inspect(folder, start=None, end=None):
    folder = Path(folder)
    missing = [s for s in SYMBOLS if not (folder/f'{s}.csv').is_file()]
    report = dict(status='blocked', missing_symbols=missing, errors=[], coverage={},
                  upstream_status='unverified', changelog_dates=[], changelog_available=False)
    frames = {}
    if missing:
        report['errors'].append('缺少官方本地导出，请通过官方插件登录并导出行情及完整分红、拆分历史')
        return report, frames
    log = folder/'DATA_CHANGELOG.md'
    if log.is_file():
        report.update(changelog_available=True, changelog_dates=sorted(set(
            re.findall(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}', log.read_text(encoding='utf-8')))))
    evidence = folder/'coverage.json'
    info = json.loads(evidence.read_text(encoding='utf-8')) if evidence.exists() else {}
    if info.get('upstream_status') in ('shared_upstream', 'verified_independent') and info.get('evidence'):
        report.update(upstream_status=info['upstream_status'], evidence=info['evidence'])
    for s in SYMBOLS:
        try:
            raw = (folder/f'{s}.csv').read_bytes()
            bars = _csv(raw, 'trade_date', COLUMNS)
            if len(bars) < 2 or (bars.iloc[:, :4] <= 0).any().any() or (bars.iloc[:, 4:] < 0).any().any():
                raise ValueError('行情无效')
            if (start and bars.index[0] > pd.Timestamp(start)) or (end and bars.index[-1] < pd.Timestamp(end)):
                raise ValueError('行情不覆盖目标区间')
            report['coverage'][s] = [str(bars.index[i].date()) for i in (0, -1)]
            body = (folder/f'{s}_actions.csv').read_bytes()
            actions = _csv(body, 'ex_date', ['cash_div', 'split_ratio'])
            if s not in info.get('actions_complete', []) or not actions.index.isin(bars.index).all():
                raise ValueError('无法确认完整分红和拆分记录')
            prior = bars.close.shift().reindex(actions.index)
            if prior.isna().any() or (actions.cash_div < 0).any() or (actions.cash_div >= prior).any() or (actions.split_ratio <= 0).any():
                raise ValueError('复权事件无效或缺少前收盘')
            frames[s] = bars, actions, digest(raw), digest(body)
        except (OSError, ValueError, KeyError) as exc:
            report['errors'].append(f'{s} 复权核验失败 {exc}')
    if not report['errors']:
        common = frames['510300'][0].index.intersection(frames['511010'][0].index)
        report['common_sessions'] = len(common)
        if len(common) < 2:
            report['errors'].append('共同交易日不足')
        else:
            report['status'] = 'admitted'
    return report, frames


def gate(folder, start=None, end=None):
    return _inspect(folder, start, end)[0]


def freeze(folder, root=Path('data/snapshots_alphapilot'), *, auxiliary_checks=None):
    report, frames = _inspect(folder)
    if report['status'] != 'admitted':
        raise ValueError(report['errors'])
    root = Path(root).resolve()
    if root.is_relative_to(Path('data/snapshots').resolve()):
        raise ValueError('禁止写入 AkShare 快照目录')
    meta = dict(schema=1, provider='AlphaPilot', adjust='hfq-synthesized',
                admission_gate=report, files={})
    if auxiliary_checks:
        meta['auxiliary_checks'] = dict(ttskill=auxiliary_checks,
            caveat='仅辅助核验，ETF 市价存在折溢价，上游与东方财富的独立性未经证实')
    blobs = {}
    for s, (bars, actions, raw_sha, event_sha) in frames.items():
        prior = bars.close.shift().reindex(actions.index)
        ratios = actions.split_ratio * prior / (prior - actions.cash_div)
        factor = ratios.reindex(bars.index, fill_value=1.).cumprod()
        bars[COLUMNS[:4]] = bars[COLUMNS[:4]].mul(factor, axis=0)
        if not np.isfinite(bars.values).all():
            raise ValueError('复权溢出')
        blobs[s] = bars.to_csv(lineterminator='\n').encode()
        meta['files'][s] = dict(sha256=digest(blobs[s]), raw_sha256=raw_sha,
            corporate_actions_sha256=event_sha, rows=len(bars),
            start=str(bars.index[0].date()), end=str(bars.index[-1].date()),
            max_abs_return=float(bars.close.pct_change().abs().max()))
    root.mkdir(parents=True, exist_ok=True)
    path = root/digest(canonical(meta))
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staging = Path(tmp)/'snapshot'
            staging.mkdir()
            dump(staging/'manifest.json', meta)
            for s, body in blobs.items():
                (staging/f'{s}.csv').write_bytes(body)
            staging.rename(path)
    read(path)
    return path


def read(path):
    path = Path(path)
    meta = json.loads((path/'manifest.json').read_text(encoding='utf-8'))
    if (digest(canonical(meta)) != path.name or meta['provider'] != 'AlphaPilot'
            or meta['adjust'] != 'hfq-synthesized' or set(meta['files']) != set(SYMBOLS)):
        raise ValueError('AlphaPilot manifest 校验失败')
    frames = {}
    for s in SYMBOLS:
        body = (path/f'{s}.csv').read_bytes()
        if digest(body) != meta['files'][s]['sha256']:
            raise ValueError(f'{s} SHA-256 校验失败')
        frames[s] = _csv(body, 'trade_date', COLUMNS)
    return meta, frames
