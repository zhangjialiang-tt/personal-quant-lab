# 全局配置：标的池、时间范围、费率与初始资金

# 标的池（场内 ETF，后复权口径）
TICKERS = {
    "510300": "沪深300ETF",
    "511010": "5年期国债ETF",
}

# 数据时间范围（起始日；结束日=至今）
START_DATE = "20140101"
END_DATE = None  # None 表示至今

# 数据缓存目录
DATA_DIR = "data"

# 报告输出目录
REPORTS_DIR = "reports"

# 回测默认参数
INITIAL_CAPITAL = 100_000.0      # 初始资金（元）

# 交易摩擦（场内 ETF）
COMMISSION_RATE = 0.0002         # 双边佣金 万二
COMMISSION_MIN = 0.0             # 最低佣金（元）
SLIPPAGE_RATE = 0.0005           # 双边滑点 万五

# 目标策略权重：60% 权益 + 40% 纯债
TARGET_WEIGHTS = {"510300": 0.60, "511010": 0.40}

# 指标参数
RISK_FREE_RATE = 0.02            # 夏普比率无风险利率（年化）
TRADING_DAYS_PER_YEAR = 252
