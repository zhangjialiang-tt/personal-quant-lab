"""ETF 盈利假设：冻结行情、预注册、研究与样本外诊断、只读影子对照。"""
import argparse
import csv
from dataclasses import asdict
from datetime import datetime
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import config
from engine.backtester import Backtester, Costs, LEDGER_FIELDS
from engine.fetch_data import load_aligned
from engine.metrics import max_drawdown, underwater_days
from engine.snapshot import canonical, digest, dump, freeze, read

ZONE = ZoneInfo("Asia/Shanghai")
STRATEGY = "monthly-absolute-trend-v1"
W = dict(config.TARGET_WEIGHTS)
EQ, BOND = "510300", "511010"
# 规则与引擎变动会改变预注册身份，不用老计划给新规则背书。
SOURCE_FILES = ("run_experiment.py", "engine/backtester.py", "engine/fetch_data.py",
                "engine/metrics.py", "engine/snapshot.py", "config.py")


def date(value):
    v = pd.Timestamp(value)
    if pd.isna(v) or v.tz is not None or v != v.normalize():
        raise ValueError("请使用 YYYY-MM-DD 日期")
    return v


def source_id():
    root = Path(__file__).resolve().parent
    return digest(canonical({p: digest((root/p).read_bytes()) for p in SOURCE_FILES}))


def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    if plan["strategy"] != STRATEGY or plan["source_id"] != source_id():
        raise ValueError("计划与当前策略或引擎版本不一致")
    return plan, digest(canonical(plan))


def register(a):
    start, end = date(a.start), date(a.end)
    now = datetime.now(ZONE)
    if (end <= start or a.lookback < 20 or a.capital <= 0
            or not all(map(math.isfinite, (a.capital, a.min_net, a.min_extra, a.max_drawdown)))
            or a.min_net <= 0 or a.min_extra <= 0 or not 0 < a.max_drawdown < 1):
        raise ValueError("日期、回看期、资金或准入门槛无效")
    plan = dict(strategy=STRATEGY, source_id=source_id(),
                registered_at=now.isoformat(), holdout_start=str(start.date()),
                holdout_end=str(end.date()), lookback=a.lookback, capital=a.capital,
                min_net_return=a.min_net, min_extra=a.min_extra, max_drawdown=a.max_drawdown,
                max_underwater=a.max_underwater, costs=asdict(Costs.defaults()),
                status="prospective" if start.date() > now.date() else "retrospective",
                hypothesis="月频趋势控制权益敞口，扣费后相对静态60/40仍有增益",
                main_rule="月首第一有效交易日收盘比回看期前高则60/40，否则0/100；次日开盘尝试成交",
                neighboring_lookbacks=[round(a.lookback*.8), round(a.lookback*1.2)],
                stress_cost_multiplier=2, min_eval_sessions=252)
    if a.max_underwater <= 0:
        raise ValueError("最长水下天数必须为正数")
    dump(Path(a.plan), plan)
    print(f"已保存固定计划：{a.plan}（{plan['status']}）")


def target_for(history, lookback):
    if len(history) <= lookback:
        return None
    return dict(W) if history[EQ].iloc[-1] > history[EQ].iloc[-1-lookback] else {EQ:0.0, BOND:1.0}


def trend(lookback, start):
    def signal(i, history, weights):
        d = history.index[-1]
        # 用已经走过的日期判断月首，不查看未来交易日。
        if d != start and i > 0 and d.to_period("M") == history.index[-2].to_period("M"):
            return None
        return target_for(history, lookback)
    return signal


def result(prices, opens, tradable, start, costs, capital, mode, lookback=None, weight=None):
    entry = prices.index[prices.index >= start][0]
    if mode == "trend":
        signal = trend(lookback, entry)
    else:
        w = W if weight is None else {EQ:weight, BOND:1-weight}
        signal = lambda i, p, current: dict(w) if p.index[-1] == entry else None
    bt = Backtester(prices, opens, signal, start=entry, costs=costs, tradable=tradable)
    curve, cost, count = bt.run(capital)
    mdd, _, _ = max_drawdown(curve)
    blocks = curve.resample("YS").last().dropna()
    prev = blocks.shift(1, fill_value=capital)
    return {
        "net_pnl": float(curve.iloc[-1]-capital),
        "net_return": float(curve.iloc[-1]/capital-1),
        "max_drawdown": float(mdd), "underwater_sessions": underwater_days(curve),
        "total_cost": cost, "rebalance_count": int(count),
        "gross_turnover": sum(x["notional"] or 0 for x in bt.ledger)/float(curve.mean()),
        "yearly_pnl": {str(day.year): float(val) for day, val in (blocks-prev).items()},
        "mean_equity_weight": float(bt.weights[EQ].mean()),
        "blocked_baskets": sum(x["status"]=="skipped" and x["ticker"] is None
                               and "偏差低于" not in (x["reason"] or "") for x in bt.ledger),
    }, bt.ledger


def market(snapshot):
    sid, frames = read(snapshot)
    prices, opens, tradable, health = load_aligned(frames=frames)
    return sid, prices, opens, tradable, health


def run(a):
    plan, pid = load_plan(a.plan)
    sid, prices, opens, tradable, _ = market(a.snapshot)
    split, end = date(plan["holdout_start"]), date(plan["holdout_end"])
    aligned_last = prices.index[-1]
    if a.stage == "research":
        prices = prices.loc[prices.index < split]
        warmup = max(plan["lookback"], *plan["neighboring_lookbacks"])
        start = prices.index[warmup] if len(prices) > warmup else split
    else:
        prices = prices.loc[:end]
        start = split
    if prices.empty or start > prices.index[-1] or sum(prices.index < start) < plan["lookback"]:
        raise ValueError("评估或信号热身数据不足")
    opens, tradable = opens.reindex(prices.index), tradable.reindex(prices.index)
    costs = Costs(**plan["costs"])
    p = plan["capital"]
    common = prices, opens, tradable
    candidate, tape = result(*common, start, costs, p, "trend", plan["lookback"])
    static, baseline_tape = result(*common, start, costs, p, "static")
    # 用候选平均权益敞口作事后归因，不能用它作可交易的盲测基准。
    matched, _ = result(*common, start, costs, p, "static", weight=candidate["mean_equity_weight"])
    stressed = Costs(costs.commission*2, costs.minimum*2, costs.slippage*2)
    stress, _ = result(*common, start, stressed, p, "trend", plan["lookback"])
    stress_baseline, _ = result(*common, start, stressed, p, "static")
    extra = candidate["net_return"] - static["net_return"]
    stress_extra = stress["net_return"] - stress_baseline["net_return"]
    tests = {"neighbor_research_only": {}, "worst_grid_start": None}
    def clears(c, delta):
        return (c["net_return"] >= plan["min_net_return"] and delta >= plan["min_extra"]
                and abs(c["max_drawdown"]) <= plan["max_drawdown"]
                and c["underwater_sessions"] <= plan["max_underwater"])
    if a.stage == "research":
        for n in plan["neighboring_lookbacks"]:
            if sum(prices.index < start) < n:
                continue
            c, _ = result(*common, start, costs, p, "trend", n)
            tests["neighbor_research_only"][str(n)] = c["net_return"]-static["net_return"]
    eval_index = prices.index[prices.index >= start]
    # 用事前固定的 63 日网格，终点前保留至少 126 日，不事后挑一个入场点。
    scenarios = []
    for day in eval_index[:max(0,len(eval_index)-125):63]:
        c, _ = result(*common, day, stressed, p, "trend", plan["lookback"])
        b, _ = result(*common, day, stressed, p, "static")
        scenarios.append((abs(c["max_drawdown"]), str(day.date()), c["net_return"],
                          c["net_return"]-b["net_return"], c["underwater_sessions"]))
    if scenarios:
        tests["worst_grid_start"] = max(scenarios)
    reasons = []
    failure = False
    status = "证据不足"
    registered = pd.Timestamp(plan["registered_at"]).tz_convert(str(ZONE)).date()
    if a.stage != "audit":
        reasons.append("研究段结果不能用于准入")
    elif plan["status"] != "prospective" or registered >= split.date():
        reasons.append("历史回放，不是事前注册的前瞻样本")
    if a.stage == "audit" and (
            len(eval_index) < plan["min_eval_sessions"] or aligned_last < end
            or end.date() >= datetime.now(ZONE).date()):
        reasons.append("样本外窗口未结束、期末行情未齐或交易日数不足")
    if candidate["blocked_baskets"] or static["blocked_baskets"]:
        reasons.append("存在无法模拟成交的篮子，需确认数据和可交易性")
    if not clears(candidate, extra):
        failure = True
        reasons.append("正常成本下净收益、相对收益或风险指标未同时达到门槛")
    if not clears(stress, stress_extra):
        failure = True
        reasons.append("双倍成本下未同时达到门槛")
    if scenarios and any(dd > plan["max_drawdown"] or underwater > plan["max_underwater"]
                         for dd, _, _, _, underwater in scenarios):
        failure = True
        reasons.append("不同起点压力测试触及风险上限")
    if not reasons:
        status = "通过"
    elif failure and a.stage == "audit" and plan["status"] == "prospective" and len(reasons) == sum(
            "门槛" in x or "风险上限" in x for x in reasons):
        status = "不通过"
    record = dict(
        status=status, reasons=reasons, stage=a.stage, strategy=STRATEGY, plan_id=pid,
        snapshot_id=sid, start=str(eval_index[0].date()), end=str(eval_index[-1].date()),
        sessions=len(eval_index), candidate=candidate, static_60_40=static,
        hindsight_exposure_control=matched, extra_return=extra, stress_extra=stress_extra,
        stress_candidate=stress, stress_baseline=stress_baseline, checks=tests)
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=False)
    dump(dest/"diagnosis.json", record)
    heading = ("# ETF 盈利诊断\n\n"
               f"**{status}**｜{record['start']} 至 {record['end']}｜{len(eval_index)} 个共同交易日\n\n"
               f"- 候选扣费后：{candidate['net_pnl']:+,.2f} 元（{candidate['net_return']:+.2%}）\n"
               f"- 静态 60/40：{static['net_pnl']:+,.2f} 元；候选增量 {candidate['net_pnl']-static['net_pnl']:+,.2f} 元（{100*extra:+.2f} 个百分点）\n"
               f"- 敞口接近的事后对照：候选高出 {100*(candidate['net_return']-matched['net_return']):+.2f} 个百分点，不等于已识别择时收益。\n"
               f"- 双倍成本下增量：{100*stress_extra:+.2f} 个百分点；候选最大回撤 {candidate['max_drawdown']:.2%}，最长水下 {candidate['underwater_sessions']} 个交易日。\n"
               "- 判断依据：" + ("；".join(reasons) if reasons else "达到本计划门槛，只允许下一阶段影子验证") +
               "。\n\n成交为复权日线模拟，使用分数份额；未模拟涨跌停排队、委托单位和真实成交，不可视作券商报价。详见 JSON 与逐笔流水。\n")
    (dest/"diagnosis.md").write_text(heading, encoding="utf-8")
    for name, rows in (("candidate", tape), ("static_60_40", baseline_tape)):
        with (dest/f"{name}_ledger.csv").open("x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=("strategy", "snapshot_id", "plan_id", *LEDGER_FIELDS))
            writer.writeheader()
            writer.writerows(dict(x, strategy=name, snapshot_id=sid, plan_id=pid) for x in rows)
    print(heading)


def shadow(a):
    plan, pid = load_plan(a.plan)
    audit = json.loads(Path(a.audit).read_text(encoding="utf-8"))
    if (audit.get("status") != "通过" or audit.get("stage") != "audit"
            or audit.get("plan_id") != pid or plan["status"] != "prospective"):
        raise ValueError("未通过前瞻样本外准入，不生成影子信号")
    sid, prices, opens, tradable, _ = market(a.snapshot)
    today = pd.Timestamp(datetime.now(ZONE).date())
    last = prices.index[-1]
    if last <= date(plan["holdout_end"]) or not 0 <= (today-last).days <= 4:
        raise ValueError("快照尚未超过验证期或已陈旧")
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=True)
    if a.signal:
        signal = json.loads(Path(a.signal).read_text(encoding="utf-8"))
        day = date(signal["signal_date"])
        if signal["plan_id"] != pid:
            raise ValueError("信号不属于本计划")
        future = prices.index[prices.index > day]
        if len(future) == 0:
            raise ValueError("下一共同交易日尚无行情")
        nxt = future[0]
        recorded = pd.Timestamp(signal["recorded_at"]).tz_convert(str(ZONE))
        if recorded >= (nxt + pd.Timedelta(hours=9)).tz_localize(str(ZONE)):
            raise ValueError("该信号未在观察日 09:00 前留档，不能计作前瞻执行观察")
        valid = {t:bool(tradable.loc[nxt,t] and Backtester._valid_price(opens.loc[nxt,t])) for t in W}
        target = dest / f"{day.date()}-observation.json"
        dump(target, dict(plan_id=pid, snapshot_id=sid, origin_signal_sha256=digest(canonical(signal)),
                          date=str(nxt.date()), observed_adjusted_open={t:float(opens.loc[nxt,t])
                          if valid[t] else None for t in W}, observable=valid, actual_fill=False))
    else:
        if len(prices)<2 or last.to_period("M") == prices.index[-2].to_period("M"):
            print("非月度信号日，无新记录")
            return
        w = target_for(prices, plan["lookback"])
        if w is None:
            raise ValueError("信号历史不足")
        target = dest / f"{last.date()}-signal.json"
        dump(target, dict(plan_id=pid, snapshot_id=sid, signal_date=str(last.date()),
                          recorded_at=datetime.now(ZONE).isoformat(),
                          target_weights=w, actual_order=False))
    print(f"只读影子记录：{target}")


def main():
    top = argparse.ArgumentParser(description=__doc__)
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
    a = top.parse_args()
    try:
        if a.command == "freeze":
            print(freeze(a.out, refresh=a.refresh))
        else:
            {"register":register,"run":run,"shadow":shadow}[a.command](a)
    except (ValueError, OSError, KeyError) as exc:
        top.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
