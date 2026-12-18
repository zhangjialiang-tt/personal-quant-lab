"""从仓库入口验证命令注册，不需要联网或真实仓位。"""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("args", "term"), [
    (["--help"], "weekly-check"),
    (["backtest", "--help"], "initial_capital"),
    (["experiment", "--help"], "freeze"),
    (["weekly-check", "--equity", "6000", "--bond", "4000"], "无需操作"),
])
def test_public_cli(args, term):
    result = subprocess.run([sys.executable, "-m", "quant_lab", *args], cwd=ROOT,
                            capture_output=True, encoding="utf-8", env=_utf8_env(), check=True)
    assert term in result.stdout


def _utf8_env():
    import os

    return {**os.environ, "PYTHONIOENCODING":"utf-8"}
