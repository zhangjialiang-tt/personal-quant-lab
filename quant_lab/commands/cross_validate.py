"""离线交叉验证，仅读取指定数据。"""
import argparse
from pathlib import Path

from quant_lab.cross_validation.matrix import run_matrix
from quant_lab.cross_validation.report import write_report
from quant_lab.cross_validation.strategies import STRATEGY_NAMES


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m quant_lab cross-validate')
    sub = parser.add_subparsers(dest='command', required=True)
    from quant_lab.cross_validation import alphapilot_data as alpha
    for cmd in ('gate', 'freeze-alphapilot'):
        source = sub.add_parser(cmd, description=alpha.__doc__)
        source.add_argument('--source', type=Path, default=Path('data/alphapilot'))
        if cmd == 'gate':
            source.add_argument('--out', type=Path, default=Path('reports'))
            source.add_argument('--start')
            source.add_argument('--end')
    engine = sub.add_parser('engine')
    engine.add_argument('--snapshot', required=True, type=Path)
    engine.add_argument('--strategy', choices=STRATEGY_NAMES)
    engine.add_argument('--zero-cost', action='store_true')
    engine.add_argument('--out', type=Path, default=Path('reports'))
    matrix = sub.add_parser('matrix')
    matrix.add_argument('--snapshot', required=True, type=Path)
    matrix.add_argument('--alpha-snapshot', type=Path, default=Path('data/snapshots_alphapilot'))
    matrix.add_argument('--strategy', choices=STRATEGY_NAMES)
    matrix.add_argument('--zero-cost', action='store_true')
    matrix.add_argument('--out', type=Path, default=Path('reports'))
    args = parser.parse_args(argv)
    alpha_snapshot = getattr(args, 'alpha_snapshot', None)
    try:
        if args.command == 'gate':
            gate = alpha.gate(args.source, args.start, args.end)
            print(write_report(args.out, 'gate', gate), gate['status'])
            if gate['status'] != 'admitted':
                parser.error(str(gate['errors']))
            return
        if args.command == 'freeze-alphapilot':
            print(alpha.freeze(args.source))
            return
        result = run_matrix(args.snapshot, args.strategy, args.zero_cost,
                            matrix=args.command == 'matrix',
                            alpha_snapshot=alpha_snapshot)
        name = f"{args.command}_{args.strategy or 'all'}_{'zero' if args.zero_cost else 'default'}"
        print(write_report(args.out, name, result))
        for pair, group in result['comparisons'].items():
            if 'skipped' in group:
                print(pair, 'skipped')
                continue
            verdicts = [(k, v) for k, v in group.items() if isinstance(v, dict)]
            for key, item in verdicts:
                print(pair, key, item['verdict'])
        if any(item.get('verdict') == 'fail'
               for group in result['comparisons'].values()
               for item in group.values() if isinstance(item, dict)):
            raise SystemExit(1)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.error(str(exc))
