from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from quant_lab.engine.backtester import Backtester, Costs
from quant_lab.market_data import snapshot
from quant_lab.market_data.fetch import load_aligned
from quant_lab.research import register, run, shadow, target_for


def frames():
    days = pd.bdate_range("2020-01-02", periods=700, name="trade_date")
    return {t: pd.DataFrame({"open": vals, "close": vals, "volume": 1, "amount": 2}, index=days)
            for t, vals in [("510300", [100+i*.01 for i in range(len(days))]),
                            ("511010", [100+i*.02 for i in range(len(days))])]}


def test_gap_and_fill_do_not_depend_on_execution_day_close():
    days = pd.bdate_range("2024-01-01", periods=4)
    opens = pd.DataFrame({"a":[10, 20, 10, 10], "b":[10, 10, 20, 10]}, index=days)
    quantities = []
    for close_today in [10, 999]:
        close = opens.copy()
        close.loc[days[2],"a"] = close_today
        bt = Backtester(close, opens, lambda i,p,w: {"a":1} if i==0 else
                        ({"b":1} if i==1 else None), costs=Costs(0,0,0))
        bt.run(1000)
        assert bt.ledger[0]["signal_date"] == days[0]
        assert bt.ledger[0]["execution_date"] == days[1]
        assert bt.ledger[0]["quantity"] == 50
        quantities.append(bt.ledger[-1]["quantity"])
    assert quantities == [25,25]


def test_invalid_open_leaves_cash_and_reports_skip():
    days = pd.bdate_range("2024-01-01", periods=3)
    close = pd.DataFrame({"a":[10,10,10]}, index=days)
    opens = close.astype(float)
    opens.loc[days[1],"a"] = float("nan")
    bt = Backtester(close, opens, lambda i,p,w: {"a":1} if i==0 else None)
    eq,cost,count = bt.run(1000)
    assert eq.eq(1000).all() and cost == count == 0
    assert bt.ledger[0]["status"] == "skipped" and "缺失" in bt.ledger[0]["reason"]


def test_ledger_costs_and_signal_visibility():
    days = pd.bdate_range("2024-01-01", periods=4)
    prices = pd.DataFrame({"a":10.0,"b":10.0}, index=days)
    def signal(i,p,w):
        assert len(p) == i+1
        return {"a":.6,"b":.4} if not i else None
    bt = Backtester(prices, prices, signal, costs=Costs(.001, 5, .002))
    eq,cost,count = bt.run(1000)
    assert count == 1 and cost == pytest.approx(sum(x["total_cost"] for x in bt.ledger))
    assert eq.iloc[-1] == pytest.approx(1000-cost)
    assert all(x["cash_after"] >= 0 for x in bt.ledger)
    assert all(x["simulated_fill"] == pytest.approx(10.02) for x in bt.ledger)
    assert bt.weights.loc[days[1],"a"] == pytest.approx(.6,abs=.003)


def test_snapshot_and_retrospective_gate(tmp_path, monkeypatch):
    raw = frames()
    monkeypatch.setattr(snapshot,"fetch_etf",lambda t,**kw: raw[t])
    path = snapshot.freeze(tmp_path/"snap")
    assert snapshot.freeze(tmp_path/"snap")==path
    sid, loaded = snapshot.read(path)
    assert len(sid)==64
    close,opens,tradable,_ = load_aligned(frames=loaded)
    assert tradable.to_numpy().all() and len(close)==len(opens)
    plan = tmp_path/"plan.json"
    register(SimpleNamespace(plan=plan,start=str(close.index[450].date()),end=str(close.index[-1].date()),
                             lookback=63,capital=10_000,min_net=.001,min_extra=.001,
                             max_drawdown=.3,max_underwater=200))
    audit = tmp_path/"audit"
    run(SimpleNamespace(plan=plan,snapshot=path,stage="audit",out=audit))
    assert "历史回放" in (audit/"diagnosis.md").read_text()
    assert "证据不足" in (audit/"diagnosis.md").read_text()
    assert (audit/"candidate_ledger.csv").is_file()
    with pytest.raises(ValueError,match="未通过"):
        shadow(SimpleNamespace(plan=plan,snapshot=path,audit=audit/"diagnosis.json",out=tmp_path/"shadow",signal=None))
    f = path/"510300.csv"
    f.write_bytes(f.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="散列"):
        snapshot.read(path)


def test_rule_uses_only_visible_history():
    x = frames()["510300"][["close"]].rename(columns={"close":"510300"})
    assert target_for(x.iloc[:30],30) is None
    assert target_for(x.iloc[:31],30)["510300"] == .6
    y = x.iloc[:31].iloc[::-1]
    assert target_for(y,30)["510300"] == 0


def test_shadow_signal_and_observation_are_read_only(tmp_path, monkeypatch):
    from quant_lab import research as exp
    from quant_lab.market_data.snapshot import canonical, digest, dump
    raw = frames()
    days = raw["510300"].index
    end = next(d for i,d in enumerate(days[400:],400) if d.month != days[i-1].month)
    before = {t:f.loc[:end] for t,f in raw.items()}
    monkeypatch.setattr(snapshot,"fetch_etf",lambda t,**kw: before[t])
    first = snapshot.freeze(tmp_path/"snap")
    next_day = days[days > end][0]
    monkeypatch.setattr(snapshot,"fetch_etf",lambda t,**kw: raw[t].loc[:next_day])
    later = snapshot.freeze(tmp_path/"snap")
    class Clock(datetime):
        observed_day = end

        @classmethod
        def now(cls,tz=None):
            return (cls.observed_day + pd.Timedelta(hours=23)).to_pydatetime().replace(tzinfo=tz)
    monkeypatch.setattr(exp,"datetime",Clock)
    plan = tmp_path/"plan.json"
    record = {"strategy":exp.STRATEGY, "source_id":exp.source_id(), "status":"prospective",
              "holdout_end":str((end-pd.Timedelta(days=1)).date()),"lookback":100}
    dump(plan,record)
    audit = tmp_path/"audit.json"
    dump(audit,{"status":"通过","stage":"audit","plan_id":digest(canonical(record))})
    out = tmp_path/"shadow"
    shadow(SimpleNamespace(plan=plan,audit=audit,snapshot=first,out=out,signal=None))
    sig = next(out.glob("*-signal.json"))
    original = sig.read_bytes()
    assert b'"actual_order": false' in original
    with pytest.raises(FileExistsError):
        shadow(SimpleNamespace(plan=plan,audit=audit,snapshot=first,out=out,signal=None))
    Clock.observed_day = next_day
    shadow(SimpleNamespace(plan=plan,audit=audit,snapshot=later,out=out,signal=sig))
    assert b'"actual_fill": false' in next(out.glob("*-observation.json")).read_bytes()
    assert sig.read_bytes()==original
