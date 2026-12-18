"""策略核心逻辑：股债定期/阈值再平衡。"""
import pandas as pd


def periodic_rebalance(period_days: int):
    """定期再平衡：每 period_days 个交易日收盘后发出目标权重信号。

    返回 weights_fn(day_idx, prices, current_weights) -> dict or None
    """
    def fn(day_idx, prices, current_weights):
        if day_idx % period_days == 0:
            from quant_lab.config import TARGET_WEIGHTS
            return dict(TARGET_WEIGHTS)
        return None
    return fn


def threshold_rebalance(threshold: float):
    """阈值偏离再平衡：任一资产权重偏离目标超过 threshold 时触发。

    返回 weights_fn(day_idx, prices, current_weights) -> dict or None
    """
    def fn(day_idx, prices, current_weights):
        from quant_lab.config import TARGET_WEIGHTS
        for t, tw in TARGET_WEIGHTS.items():
            if abs(current_weights.get(t, 0.0) - tw) > threshold:
                return dict(TARGET_WEIGHTS)
        return None
    return fn


# 参数敏感性扫描使用的周期（交易日数：季度≈63，半年≈126，年度≈252）
PERIOD_MAP = {"Q": 63, "2Q": 126, "Y": 252}
THRESHOLDS = [0.03, 0.05, 0.08]
