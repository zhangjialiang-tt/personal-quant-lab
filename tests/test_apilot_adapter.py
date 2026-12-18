import subprocess
import sys

import pandas as pd
import pytest

from quant_lab.cross_validation.apilot_adapter import ApilotNotInstalledError, run_apilot
from quant_lab.cross_validation.primary_adapter import run_primary
from quant_lab.engine.backtester import Costs


def test_optional(monkeypatch):
    monkeypatch.setitem(sys.modules, 'apilot', None)
    with pytest.raises(ApilotNotInstalledError, match='uv pip install'):
        run_apilot(None, None, None, initial_capital=100000)
    for command in ('backtest', 'experiment', 'weekly-check'):
        subprocess.run([sys.executable, '-c', '''
import runpy, sys
sys.argv = ['quant_lab', sys.argv[1], '--help']
try:
    runpy.run_module('quant_lab', run_name='__main__')
finally:
    assert 'apilot' not in sys.modules
''', command], check=True)


def test_gap_pending():
    pytest.importorskip('apilot')
    close = pd.DataFrame({'510300': [4., 4.3]}, index=pd.date_range('2024-01-08', periods=2))
    op = close.copy()
    op.iloc[1, 0] = 4.2
    trace, engine = run_apilot(close, op, lambda i, *_: {'510300': 1.-i},
                               initial_capital=100000, costs=Costs(0, 0, 0))
    assert trace.equity.iloc[-1] / 100000 == pytest.approx(4.3/4.2)
    assert trace.fills.status.tolist() == ['filled', 'pending']
    assert engine.trades[0].datetime == pd.Timestamp('2024-01-09 09:30')
    assert len(engine.trades) == 1


@pytest.mark.parametrize('costs', [Costs(0, 0, 0), Costs.defaults()])
def test_reserve(costs):
    pytest.importorskip('apilot')
    close = pd.DataFrame({'510300': [4., 4.2, 4.5, 4.1], '511010': [100., 102., 103., 101.]},
                         index=pd.date_range('2024-01-08', periods=4))
    def signal(i, *_):
        return [{'510300': .6, '511010': .4}, {'511010': 1.}, {'510300': 1.}, None][i]
    a, b = [run(close, close, signal, initial_capital=100000, costs=costs)[0]
            for run in (run_primary, run_apilot)]
    assert b.signals.equals(a.signals)
    assert b.balances.cash.min() >= -1e-8
    rate = costs.commission + costs.slippage
    assert b.holdings.iloc[1]['510300'] == pytest.approx(60000 / (1+rate) / 4.2, abs=1e-9)
    for x, y in [(a.equity,b.equity), (a.holdings,b.holdings), (a.balances,b.balances)]:
        assert (x-y).abs().to_numpy().max() < 1e-7
    assert abs(a.trades.total_cost.sum() - b.trades.total_cost.sum()) < 1e-8


def test_boundary():
    pytest.importorskip('apilot')
    close = pd.DataFrame({'510300': [4., 4.]}, index=pd.date_range('2024-01-08', periods=2))
    trace, engine = run_apilot(close, close, lambda i, *_: None if i else {'510300': .05}, initial_capital=100)
    assert trace.metadata['boundary_events'][0]['notional'] == 5
    assert not engine.trades
