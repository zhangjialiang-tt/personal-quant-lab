"""统一入口：在仓库根目录运行 python -m quant_lab。"""
import argparse
from importlib import import_module
import sys

COMMANDS = {
    "cross-validate": "双引擎与双数据源交叉验证",
    "backtest": "基准回测、参数扫描和图表",
    "experiment": "行情快照、计划登记、盈利诊断和影子记录",
    "weekly-check": "按手工输入仓位检查周度偏离，不交易",
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="python -m quant_lab", description=__doc__,
        epilog="；".join(f"{name}：{help_text}" for name, help_text in COMMANDS.items()),
    )
    parser.add_argument("command", choices=COMMANDS)
    if not argv:
        parser.print_help()
        return
    cmd = parser.parse_args(argv[:1]).command
    module = import_module(".commands." + cmd.replace("-", "_"), package=__package__)
    return module.main(argv[1:])


if __name__ == "__main__":
    main()
