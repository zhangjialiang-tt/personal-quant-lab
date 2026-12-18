## 任务：构建 `quant-fund-lab` 基金量化回测与验证工程脚手架

你是一名严谨的量化系统工程师。请在当前 `quant-fund-lab/` 目录下，严格按照以下工程规范，从零补全数据拉取、通用回测引擎、指标统计、可视化绘图、参数敏感性测试以及自动化信号提醒模块，并完成端到端运行验证。

### 1. 目标目录结构

请确保生成以下清晰、解耦的目录与文件结构（如 `data/` 已有数据则复用，不要覆盖已有缓存）：

```
quant-fund-lab/
├── .gitignore                 # 忽略 .venv/, __pycache__/, data/*.csv, reports/*.png
├── requirements.txt           # akshare, pandas, numpy, matplotlib, pytest
├── config.py                  # 全局配置（标的池、起止日期、默认费率与滑点）
├── engine/
│   ├── __init__.py
│   ├── fetch_data.py          # AkShare 后复权数据拉取、本地 CSV 缓存与数据体检
│   ├── backtester.py          # 通用逐日回测引擎（严格防未来函数 + 真实摩擦建模）
│   ├── metrics.py             # 核心绩效指标计算（CAGR、最大回撤、卡玛、夏普、最长水下天数等）
│   └── plotter.py             # 标准化图表输出（净值对比图 + 水下回撤图，解决中文乱码）
├── strategies/
│   ├── __init__.py
│   └── rebalance.py           # 股债平衡策略（支持定期再平衡 + 阈值偏离再平衡）
├── signals/
│   └── weekly_check.py        # 只读信号脚本：读取最新收盘价，输出当前偏离度与调仓建议
├── tests/
│   └── test_engine.py         # 核心单元测试（资金守恒、零费率对照、无未来函数校验）
└── run_backtest.py            # 主入口：跑通基准回测、对照组对比与参数敏感性扫描
```

### 2. 核心工程与金融逻辑约束（必须严格遵守）

1. **数据源与复权口径 (`engine/fetch_data.py`)**

- 默认标的池：`510300`（沪深300ETF，权益）、`511010`（5年期国债ETF，纯债）。
- 时间范围：`20140101` 至今，强制使用 `ak.fund_etf_hist_em(…, adjust="hfq")` 拉取**后复权**日线数据。
- 实现本地 CSV 缓存机制（文件已存在且非强制刷新时直接读本地），并对齐两只标的的共同交易日（Inner Join）。
- 打印数据体检报告：起止日期、交易日总数、缺失值数量、单日涨跌幅超过 15% 的异常跳变数。

1. **防未来函数与真实摩擦 (`engine/backtester.py`)**

- **严禁未来函数**：必须按时间序列逐日推进。T 日收盘后计算持仓比例与调仓信号，**强制在 T+1 日开盘价（或明确配置的 T+1 收盘价）执行调仓**，禁止用 T 日收盘价计算信号并在同日收盘价成交。
- **交易摩擦建模**：场内 ETF 默认双边佣金 `0.0002`（万二，最低 0 元或可配置），双边滑点 `0.0005`（万五）。所有买入/卖出必须扣除真实交易成本，并累计记录总交易成本与年化换手率。
- **初始资金**：默认 `100,000` 元，支持通过参数传入。

1. **策略与对照组 (`strategies/rebalance.py` & `run_backtest.py`)**

- 实现目标策略：**60% 510300 + 40% 511010** 股债平衡。
- 必须同周期运行以下两个对照组（Benchmark）：
  1. `Buy & Hold (100% 510300)`：全仓沪深300买入持有。
  2. `Static 60/40`：初始 60/40 买入后永不再平衡。
- **参数敏感性扫描（防过拟合）**：在 `run_backtest.py` 中自动对比以下参数组合，并在终端打印汇总对比表：
  - 定期再平衡周期：`季度 (Q)`、`半年 (2Q)`、`年度 (Y)`。
  - 阈值偏离再平衡：偏离度超过 `3%`、`5%`、`8%` 时触发。

1. **核心指标 (`engine/metrics.py`)**

- 对每个策略与对照组统一输出：
  - `CAGR`（年化收益率）
  - `Max Drawdown`（最大回撤及发生起止日期）
  - `Calmar Ratio`（卡玛比率 = CAGR / |Max DD|）
  - `Sharpe Ratio`（假设无风险利率 2%）
  - `Max Underwater Days`（最长水下套牢交易日数）
  - `Total Cost`（总交易摩擦成本）与 `Rebalance Count`（调仓次数）

1. **可视化输出 (`engine/plotter.py`)**

- 在 `reports/` 目录下自动保存两张高清 PNG 图表（300 DPI）：
  1. `equity_curve.png`：策略与对照组的归一化净值对比曲线。
  2. `drawdown_curve.png`：水下回撤对比曲线。
- 自动适配 Windows/Linux 中文字体（如 `SimHei` / `Microsoft YaHei` / `DejaVu Sans` 兜底），避免中文显示为方块。

1. **实盘信号脚本 (`signals/weekly_check.py`)**

- 接收用户当前持仓市值（可通过命令行参数传入，如 `--equity 65000 --bond 35000`），计算当前股债比例与目标 60/40 的偏离度，并给出明确的"无需操作"或"卖出 A 金额 X 元，买入 B 金额 X 元"的执行建议。

### 3. 执行与自我验收标准

代码编写完成后，请直接在终端依次执行以下验证，直到全部通过：

1. 运行 `pytest tests/test_engine.py`，确保所有单元测试（含零费率资金守恒校验）全部 PASS。
2. 运行 `python run_backtest.py`，确保：

- 成功拉取并缓存数据，体检无缺失值；
- 终端完整打印基准对比表与参数敏感性扫描表；
- `reports/equity_curve.png` 和 `reports/drawdown_curve.png` 成功生成且文件非空。

1. 运行 `python signals/weekly_check.py --equity 68000 --bond 32000`，验证信号输出格式清晰准确。
2. 最后用简洁的摘要汇报运行结果（重点列出 60/40 半年再平衡 vs 100% 沪深300 的核心指标对比）。
