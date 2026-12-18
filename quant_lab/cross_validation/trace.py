"""六级归一化回测轨迹：两套引擎输出的统一数据契约与序列化。

六级自上而下：
1. signals      每日目标权重信号（T 日收盘产生）
2. fills        成交明细（T+1 日开盘执行）
3. trades       成交数量与交易成本
4. balances     每日收盘现金与持仓
5. equity       每日收盘总资产
6. metrics      统一由 quant_lab.engine.metrics 计算的汇总指标
"""
import json
import math
from dataclasses import dataclass, field

import pandas as pd

from quant_lab.engine.metrics import all_metrics

LEVEL_NAMES = ("signals", "fills", "trades", "balances", "equity", "metrics")

SIGNAL_FIELDS = ("signal_date", "target_weights")
FILL_FIELDS = ("signal_date", "execution_date", "ticker", "side", "status",
               "reference_open", "fill_price", "reason")
TRADE_FIELDS = ("execution_date", "ticker", "side", "quantity", "total_cost")
BALANCE_FIELDS = ("date", "cash")
EQUITY_FIELDS = ("date", "equity")

# 序列化为纯 JSON 兼容结构的列（date 字段转 ISO 字符串，其余原样）
_RECORD_DATE_FIELDS = {"signal_date", "execution_date", "date"}


def _records(df: pd.DataFrame, fields, date_index=False) -> list[dict]:
    """DataFrame → list[dict]，日期列转 ISO 字符串，便于 JSON 往返。"""
    if date_index:
        df = df.rename_axis('date').reset_index()
    df = df[list(fields)]
    out = []
    for row in df.to_dict("records"):
        rec = {}
        for k, v in row.items():
            if not isinstance(v, dict) and pd.isna(v):
                v = None
            elif k in _RECORD_DATE_FIELDS:
                v = pd.Timestamp(v).date().isoformat()
            rec[k] = v
        out.append(rec)
    return out


@dataclass
class NormalizedTrace:
    """一套引擎在一次回测中的完整六级轨迹。"""

    signals: pd.DataFrame     # signal_date, target_weights(dict)
    fills: pd.DataFrame       # 成交/跳过明细
    trades: pd.DataFrame      # 已成交的数量与成本
    balances: pd.DataFrame    # date, cash
    holdings: pd.DataFrame    # date × ticker 持股数
    equity: pd.Series         # date → 总资产
    metrics: dict             # all_metrics(equity, ...) 统一口径
    metadata: dict = field(default_factory=dict)

    def validate(self) -> None:
        """结构性自检：六级齐全、逐日索引对齐。"""
        if list(self.equity.index) != list(self.balances.index):
            raise ValueError("equity 与 balances 日期索引不一致")
        if list(self.equity.index) != list(self.holdings.index):
            raise ValueError("equity 与 holdings 日期索引不一致")

    def to_dict(self) -> dict:
        return {
            "signals": _records(self.signals, SIGNAL_FIELDS),
            "fills": _records(self.fills, FILL_FIELDS),
            "trades": _records(self.trades, TRADE_FIELDS),
            "balances": _records(self.balances, BALANCE_FIELDS, date_index=True),
            "holdings": {str(c.date()): {t: float(v) for t, v in row.items()}
                         for c, row in self.holdings.iterrows()},
            "equity": {str(c.date()): float(v) for c, v in self.equity.items()},
            "metrics": {k: (None if v is None or isinstance(v, float) and not math.isfinite(v) else
                            (str(v) if hasattr(v, "isoformat") else v))
                        for k, v in self.metrics.items()},
            "metadata": self.metadata,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False)

    @classmethod
    def summary_metrics(cls, equity: pd.Series, total_cost: float = 0.0,
                        rebalance_count: int = 0) -> dict:
        """统一指标口径：只允许经 quant_lab.engine.metrics 计算。"""
        return all_metrics(equity, total_cost, rebalance_count)
