"""通用逐日回测引擎：严格防未来函数 + 真实摩擦建模。

约定：策略函数在每个交易日 T 收盘后给出目标权重 signal(T)；
引擎在 T+1 日以开盘价 + 滑点执行调仓，严禁用 T 日收盘价同日成交。
"""
import numpy as np
import pandas as pd

import config


class Backtester:
    """逐日回测引擎。

    Args:
        prices: DataFrame（index=交易日，columns=标的收盘价）
        opens:  DataFrame（同结构，开盘价），用于 T+1 执行
        weights_fn: callable(day_idx, prices, current_weights) -> dict{ticker: weight}
                    在 T 日收盘后调用，返回目标权重。
    """

    def __init__(self, prices: pd.DataFrame, opens: pd.DataFrame, weights_fn):
        self.prices = prices
        self.opens = opens
        self.weights_fn = weights_fn

    def _trade_cost(self, amount: float) -> float:
        c = amount * config.COMMISSION_RATE
        return max(c, config.COMMISSION_MIN) + amount * config.SLIPPAGE_RATE

    def run(self, initial_capital: float = None):
        init = config.INITIAL_CAPITAL if initial_capital is None else initial_capital
        tickers = list(self.prices.columns)
        n = len(self.prices)

        # 持仓以“份额”记账，市值 = 份额 × 当日收盘价
        cash = init
        shares = {t: 0.0 for t in tickers}
        pending_trade = None  # T 日收盘产生的调仓指令，T+1 开盘执行

        equity_curve = []
        total_cost = 0.0
        rebalance_count = 0

        for i in range(n):
            date = self.prices.index[i]
            close = self.prices.iloc[i]

            # ---- T+1 开盘执行昨日指令 ----
            if pending_trade is not None and i > pending_trade["signal_day"]:
                open_px = self.opens.iloc[i]
                target = pending_trade["target"]
                cur_vals = {t: shares[t] * close[t] for t in tickers}
                total_val = cash + sum(cur_vals.values())

                # 按目标市值差额生成订单（卖出先行，回笼现金）
                orders = []
                for t in tickers:
                    tgt_val = total_val * target.get(t, 0.0)
                    diff = tgt_val - cur_vals[t]
                    if abs(diff) > 1.0:  # 1 元以下忽略
                        orders.append((t, diff))
                orders.sort(key=lambda o: o[1])  # 卖单（负数）在前

                for t, diff in orders:
                    px = open_px[t]
                    if diff < 0:  # 卖出
                        sell_shares = min(-diff / px, shares[t])
                        proceeds = sell_shares * px
                        cost = self._trade_cost(proceeds)
                        shares[t] -= sell_shares
                        cash += proceeds - cost
                        total_cost += cost
                    else:  # 买入
                        gross = diff
                        cost = self._trade_cost(gross)
                        buy_shares = (gross - cost) / px
                        if buy_shares > 0 and cash >= gross:
                            shares[t] += buy_shares
                            cash -= gross
                            total_cost += cost
                rebalance_count += 1
                pending_trade = None

            # ---- T 日收盘：市值计价 + 策略信号 ----
            cur_vals = {t: shares[t] * close[t] for t in tickers}
            total_val = cash + sum(cur_vals.values())
            equity_curve.append((date, total_val))

            cur_w = {t: (cur_vals[t] / total_val if total_val > 0 else 0.0) for t in tickers}
            target_w = self.weights_fn(i, self.prices, cur_w)
            if target_w is not None and any(abs(cur_w[t] - target_w.get(t, 0.0)) > 1e-6 for t in tickers):
                pending_trade = {"signal_day": i, "target": target_w}

        equity = pd.Series(dict(equity_curve)).sort_index()
        return equity, total_cost, rebalance_count


def buy_and_hold(prices: pd.DataFrame, opens: pd.DataFrame, ticker: str, initial_capital: float = None):
    """100% 单标的买入持有对照组：首日开盘一次性买入，永不调仓。"""
    init = config.INITIAL_CAPITAL if initial_capital is None else initial_capital
    px0 = opens[ticker].iloc[0]
    cost0 = init * (config.COMMISSION_RATE + config.SLIPPAGE_RATE)
    shares = (init - cost0) / px0
    equity = prices[ticker] * shares
    return equity, cost0, 0
