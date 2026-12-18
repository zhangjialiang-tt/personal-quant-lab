"""从仓库入口验证命令注册，不需要联网或真实仓位。"""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("args", "term"), [
    (["--help"], "weekly-check"),
    (["cross-validate", "--help"], "engine"),
    (["cross-validate", "gate", "--help"], "--source"),
    (["cross-validate", "freeze-alphapilot", "--help"], "--source"),
    (["cross-validate", "matrix", "--help"], "--alpha-snapshot"),
    (["cross-validate", "engine", "--help"], "--zero-cost"),
    (["backtest", "--help"], "initial_capital"),
    (["experiment", "--help"], "freeze"),
    (["weekly-check", "--equity", "6000", "--bond", "4000"], "无需操作"),
])
def test_public_cli(args, term):
    result = subprocess.run([sys.executable, "-m", "quant_lab", *args], cwd=ROOT,
                            capture_output=True, encoding="utf-8", env=_utf8_env(), check=True)
    assert term in result.stdout


@pytest.mark.parametrize('cmd', ['gate', 'freeze-alphapilot'])
def test_missing_export(cmd, tmp_path, monkeypatch):
    from quant_lab.commands.cross_validate import main
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as err:
        main([cmd])
    assert err.value.code == 2
    assert not (tmp_path/'data').exists()
    if cmd == 'gate':
        assert 'blocked' in (tmp_path/'reports/gate.json').read_text(encoding='utf-8')


def _utf8_env():
    import os

    return {**os.environ, "PYTHONIOENCODING":"utf-8"}
