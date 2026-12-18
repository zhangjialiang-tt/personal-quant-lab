"""主入口：数据拉取体检 → 基准回测与对照 → 参数敏感性扫描 → 图表输出。"""
import os
import sys

import pandas as pd

import config
from engine.fetch_data import load_aligned, print_health
from engine.backtester import Backtester, buy_and_hold
from engine.metrics import all_metrics
from engine.plotter import plot_equity_curves, plot_drawdown_curves
from strategies.rebalance import periodic_rebalance, threshold_rebalance, PERIOD_MAP, THRESHOLDS


def fmt_metrics(name: str, m: dict) -> dict:
    return {
        "策略": name,
        "CAGR": f"{m['CAGR']:.2%}",
        "MaxDD": f"{m['MaxDD']:.2%}",
        "回撤区间": f"{m['DD_peak']}~{m['DD_trough']}",
        "Calmar": f"{m['Calmar']:.2f}",
        "Sharpe": f"{m['Sharpe']:.2f}",
        "最长水下(日)": m["UnderwaterDays"],
        "总成本(元)": f"{m['TotalCost']:.0f}",
        "调仓次数": m["RebalanceCount"],
    }


def main(initial_capital: float = None):
    init = config.INITIAL_CAPITAL if initial_capital is None else initial_capital

    # 1. 数据拉取与体检
    prices, opens, tradable, health = load_aligned()
    print_health(prices, health)

    curves = {}
    rows = []

    # 2. 目标策略：60/40 半年再平衡
    for period_name, days in PERIOD_MAP.items():
        bt = Backtester(prices, opens, periodic_rebalance(days), tradable=tradable)
        eq, cost, cnt = bt.run(init)
        curves[f"60/40 {period_name}再平衡"] = eq
        rows.append(fmt_metrics(f"60/40 {period_name}再平衡", all_metrics(eq, cost, cnt)))

    # 3. 阈值偏离再平衡
    for th in THRESHOLDS:
        bt = Backtester(prices, opens, threshold_rebalance(th), tradable=tradable)
        eq, cost, cnt = bt.run(init)
        curves[f"60/40 阈值{th:.0%}"] = eq
        rows.append(fmt_metrics(f"60/40 阈值{th:.0%}", all_metrics(eq, cost, cnt)))

    # 4. 对照组
    eq_bh, cost_bh, _ = buy_and_hold(prices, opens, "510300", init, tradable=tradable)
    curves["Buy&Hold 100% 510300"] = eq_bh
    rows.append(fmt_metrics("Buy&Hold 100% 510300", all_metrics(eq_bh, cost_bh, 0)))

    bt_static = Backtester(prices, opens, lambda i, p, w: dict(config.TARGET_WEIGHTS) if i == 0 else None, tradable=tradable)
    eq_st, cost_st, cnt_st = bt_static.run(init)
    curves["Static 60/40"] = eq_st
    rows.append(fmt_metrics("Static 60/40", all_metrics(eq_st, cost_st, cnt_st)))

    # 5. 汇总输出
    df = pd.DataFrame(rows)
    print("\n" + "=" * 110)
    print("基准对比表与参数敏感性扫描（60/40 股债平衡，含真实摩擦）")
    print("=" * 110)
    print(df.to_string(index=False))

    # 6. 图表
    os.makedirs(config.REPORTS_DIR, exist_ok=True)
    p1 = plot_equity_curves(curves)
    p2 = plot_drawdown_curves(curves)
    print(f"\n图表已生成: {p1}, {p2}")


if __name__ == "__main__":
    cap = float(sys.argv[1]) if len(sys.argv) > 1 else None
    main(cap)
