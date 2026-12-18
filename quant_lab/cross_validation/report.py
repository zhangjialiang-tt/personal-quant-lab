"""离线交叉验证诊断。"""
import json
from pathlib import Path

from .comparator import TOLERANCES

DISCLAIMER = '引擎一致性仅增强对历史计算正确性的信心，不能证明未来样本外盈利。'


def write_report(out, name, result):
    folder = Path(out).resolve()
    if folder.is_relative_to(Path('data').resolve()):
        raise ValueError('禁止将报告写入 data')
    folder.mkdir(parents=True, exist_ok=True)
    data = dict(result, tolerances=TOLERANCES, disclaimer=DISCLAIMER)
    lines = ['# 双引擎交叉验证', '', DISCLAIMER, '']
    for key, value in data.items():
        if key not in ('comparisons', 'disclaimer'):
            lines.extend([f'## {key}', '', '```json', json.dumps(value, ensure_ascii=False, indent=2), '```', ''])
    for pair, group in data.get('comparisons', {}).items():
        lines.append(f'## {pair}')
        if 'skipped' in group:
            lines.append(f"跳过，{group['skipped']}")
            continue
        if group and all('skipped' in item for item in group.values()):
            lines.append(f"跳过，{next(iter(group.values()))['skipped']}")
            continue
        for strategy, item in group.items():
            lines.extend(['', f"### {strategy} · {item['verdict']}", '',
                          '| 层级 | 判定 | 最大绝对偏差 | 最大相对偏差 | 首次差异及原因 |',
                          '|---|---|---:|---:|---|'])
            for level, row in item['levels'].items():
                detail = row.get('first_failure') or row['first_divergence'] or ''
                lines.append(f"| {level} | {row['verdict']} | {row['max_abs']:.9g} | {row['max_rel']:.9g} | {detail} {row.get('reason', '')} |")
            if item['excess_return'][0] is not None:
                lines.append(f"\n趋势相对静态组合累计收益差（左、右）：{item['excess_return']}")
    for attr in ('phase2', 'attribution', 'data_diff', 'admission_gate', 'alpha_snapshot_id', 'auxiliary_checks'):
        if attr not in data:
            continue
        if attr == 'data_diff':
            lines.extend(['## 数据差异（AkShare vs AlphaPilot）', '',
                          '| 标的 | 仅 AkShare | 仅 AlphaPilot | 最大字段绝对差 | 收益相关 |', '|---|---|---|---|---:|'])
            for t, d in data['data_diff'].items():
                corr = d['return_correlation']
                corr = 'NaN' if corr is None or corr != corr else f'{corr:.6f}'
                lines.append(f"| {t} | {d['only_akshare']} | {d['only_alphapilot']} | "
                             f"{d['max_abs']} | {corr} |")
            lines.append('')
        else:
            lines.extend([f'## {attr}', '', '```json',
                          json.dumps(data[attr], ensure_ascii=False, indent=2), '```', ''])
    path = folder / name
    path.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    path.with_suffix('.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return path
