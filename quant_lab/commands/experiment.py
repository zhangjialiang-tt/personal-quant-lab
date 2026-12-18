"""ETF 盈利验证：冻结行情、登记计划、运行诊断和记录影子信号。"""
import argparse

from quant_lab import config, research
from quant_lab.market_data.snapshot import freeze


def main(argv=None):
    top = argparse.ArgumentParser(prog="python -m quant_lab experiment", description=__doc__)
    sub = top.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--out", default="data/snapshots")
    f.add_argument("--refresh", action="store_true")
    p = sub.add_parser("register")
    for field in ("plan","start","end"):
        p.add_argument("--"+field, required=True)
    p.add_argument("--lookback", type=int, default=126)
    p.add_argument("--capital", type=float, default=config.INITIAL_CAPITAL)
    for field in ("min-net","min-extra","max-drawdown"):
        p.add_argument("--"+field, type=float, required=True)
    p.add_argument("--max-underwater", type=int, required=True)
    for name in ("run","shadow"):
        p = sub.add_parser(name)
        for field in ("plan","snapshot","out"):
            p.add_argument("--"+field, required=True)
        if name == "run":
            p.add_argument("--stage", choices=("research","audit"), required=True)
        else:
            p.add_argument("--audit", required=True)
            p.add_argument("--signal", help="传入已存信号，仅记录下一共同交易日观察")
    a = top.parse_args(argv)
    try:
        if a.command == "freeze":
            print(freeze(a.out, refresh=a.refresh))
        else:
            {"register": research.register, "run": research.run, "shadow": research.shadow}[a.command](a)
    except (ValueError, OSError, KeyError) as exc:
        top.exit(2, f"{exc}\n")
