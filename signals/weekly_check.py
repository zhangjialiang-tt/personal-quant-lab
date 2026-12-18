"""只读信号脚本：读取最新收盘价，计算股债偏离度并给出执行建议。"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from engine.fetch_data import fetch_etf

THRESHOLD = 0.05  # 偏离超过 5% 建议调仓


def main():
    ap = argparse.ArgumentParser(description="60/40 股债平衡偏离度检查（只读，不自动交易）")
    ap.add_argument("--equity", type=float, required=True, help="当前权益仓位市值（元），如 510300 持仓")
    ap.add_argument("--bond", type=float, required=True, help="当前债券仓位市值（元），如 511010 持仓")
    args = ap.parse_args()

    total = args.equity + args.bond
    w_eq = args.equity / total
    w_bond = args.bond / total
    dev_eq = w_eq - config.TARGET_WEIGHTS["510300"]
    dev_bond = w_bond - config.TARGET_WEIGHTS["511010"]

    print("=" * 56)
    print("60/40 股债平衡 · 周度偏离检查（只读信号）")
    print("=" * 56)
    print(f"总市值: {total:,.0f} 元")
    print(f"当前比例: 权益 {w_eq:.1%} / 债券 {w_bond:.1%}")
    print(f"目标比例: 权益 {config.TARGET_WEIGHTS['510300']:.0%} / 债券 {config.TARGET_WEIGHTS['511010']:.0%}")
    print(f"偏离度:  权益 {dev_eq:+.1%} / 债券 {dev_bond:+.1%}")

    if abs(dev_eq) <= THRESHOLD:
        print(f"\n结论: 无需操作（偏离未超过 {THRESHOLD:.0%} 阈值）")
    else:
        tgt_eq = total * config.TARGET_WEIGHTS["510300"]
        tgt_bond = total * config.TARGET_WEIGHTS["511010"]
        if dev_eq > 0:
            print(f"\n建议: 卖出 510300 金额 {args.equity - tgt_eq:,.0f} 元，"
                  f"买入 511010 金额 {tgt_bond - args.bond:,.0f} 元")
        else:
            print(f"\n建议: 卖出 511010 金额 {args.bond - tgt_bond:,.0f} 元，"
                  f"买入 510300 金额 {tgt_eq - args.equity:,.0f} 元")
        print("（按 T+1 执行纪律，于下一交易日操作；本脚本不自动下单）")
    print("=" * 56)


if __name__ == "__main__":
    main()
