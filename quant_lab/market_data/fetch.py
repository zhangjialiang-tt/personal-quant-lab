"""AkShare 后复权 ETF 数据拉取、本地 CSV 缓存与数据体检。"""
import os

import pandas as pd
import akshare as ak

from quant_lab import config


def _cache_path(ticker: str) -> str:
    return os.path.join(config.DATA_DIR, f"{ticker}.csv")


def fetch_etf(ticker: str, start: str = None, end: str = None, force_refresh: bool = False) -> pd.DataFrame:
    """拉取单只 ETF 后复权日线；本地缓存命中则直接读取。

    返回 DataFrame: index=trade_date (DatetimeIndex), columns=[open, high, low, close, volume, amount]
    """
    start = start or config.START_DATE
    end = end or config.END_DATE or pd.Timestamp.today().strftime("%Y%m%d")
    path = _cache_path(ticker)

    if os.path.exists(path) and not force_refresh:
        df = pd.read_csv(path, parse_dates=["trade_date"], index_col="trade_date")
    else:
        raw = ak.fund_etf_hist_em(
            symbol=ticker, period="daily",
            start_date=start, end_date=end, adjust="hfq",
        )
        df = raw.rename(columns={
            "日期": "trade_date", "开盘": "open", "收盘": "close",
            "最高": "high", "最低": "low", "成交量": "volume", "成交额": "amount",
        })
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        df = df.set_index("trade_date").sort_index()
        df = df[["open", "high", "low", "close", "volume", "amount"]]
        os.makedirs(config.DATA_DIR, exist_ok=True)
        df.to_csv(path)

    # 按请求范围裁剪
    df = df.loc[pd.Timestamp(start):pd.Timestamp(end)]
    return df


def load_aligned(tickers=None, start=None, end=None, force_refresh=False, *, frames=None):
    """加载多只标的并对齐共同交易日（Inner Join）。

    返回 (prices, opens, tradable, health)：开盘缺失不向前填充。
    """
    tickers = tickers or list(config.TICKERS)
    closes, opens, tradable, health = {}, {}, {}, {}
    for t in tickers:
        df = frames[t] if frames is not None else fetch_etf(t, start, end, force_refresh)
        if df.empty or not df.index.is_unique or not df.index.is_monotonic_increasing:
            raise ValueError(f"{t}: 行情为空、日期重复或乱序")
        opens[t] = df["open"]
        tradable[t] = (df["volume"] > 0) & (df["amount"] > 0)
        closes[t] = df["close"]
        jumps = int((df["close"].pct_change().abs() > 0.15).sum())
        health[t] = {
            "start": df.index.min().date(),
            "end": df.index.max().date(),
            "days": len(df),
            "missing": int(df.isna().sum().sum()),
            "jump_gt15pct": jumps,
        }
    prices = pd.DataFrame(closes).dropna()  # inner join 共同交易日
    if prices.empty:
        raise ValueError("不存在共同交易日")
    for t in tickers:
        health[t]["not_aligned"] = len(closes[t].index.difference(prices.index))
    return prices, pd.DataFrame(opens).reindex(prices.index), pd.DataFrame(tradable).reindex(prices.index), health


def print_health(prices: pd.DataFrame, health: dict) -> None:
    print("=" * 60)
    print("数据体检报告")
    print("=" * 60)
    for t, h in health.items():
        name = config.TICKERS.get(t, t)
        print(f"[{t} {name}] {h['start']} ~ {h['end']} | 交易日 {h['days']} | "
              f"缺失值 {h['missing']} | 单日涨跌幅>15% 异常 {h['jump_gt15pct']} 天")
    print(f"对齐后共同交易日: {len(prices)} ({prices.index.min().date()} ~ {prices.index.max().date()})")
    print(f"对齐后缺失值: {int(prices.isna().sum().sum())}")
    if prices.isna().sum().sum() > 0:
        print("!! 存在缺失值，请检查数据源")
    print("=" * 60)
