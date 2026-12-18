"""首期候选：按已知收盘价判断月频趋势。"""
from quant_lab.config import TARGET_WEIGHTS


def target_for(history, lookback):
    if len(history) <= lookback:
        return None
    return dict(TARGET_WEIGHTS) if history["510300"].iloc[-1] > history["510300"].iloc[-1-lookback] else {"510300": 0.0, "511010": 1.0}


def trend(lookback, start):
    def signal(i, history, weights):
        d = history.index[-1]
        # 用已经走过的日期判断月首，不查看未来交易日。
        if d != start and i > 0 and d.to_period("M") == history.index[-2].to_period("M"):
            return None
        return target_for(history, lookback)
    return signal
