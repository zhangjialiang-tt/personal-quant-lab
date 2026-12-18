# personal-quant-lab AGENTS.md

## 终极目标（不得遗忘或替换）

**老张的终极目标是在股票／基金交易上赚钱。** 回测、风控、诊断报告、自动化和代码质量都是为这个目标服务的手段，不能替代它。也不能为了追求收益而突破风险红线。

- 每个研究任务先说清它要验证哪条盈利假设，或要消除哪种会误判盈利的偏差。改入口、搭环境、出图、跑通测试只是工程进展，不能写成盈利已经验证。
- 评估主动策略，既看扣除真实交易成本后的净收益，也看相对同周期、可比风险基准的额外收益。报告必须区分市场上涨带来的收益与交易规则带来的额外收益；证据不足就直说，不改口径硬凑结论。
- 应急和刚需资金不参与实验。风险红线、资金投入和实盘执行权归老张；Agent 不自动下单。

工程验证要求见 [指导手册](docs/2-AI%20辅助回测与工程化验证指导手册.md)，阶段范围和验收见 [路线图](docs/roadmap.md)，README 为快速入口。不要用旧文档里的项目定位弱化上述终极目标。

## 环境与运行
- 统一解释器：`C:\Users\zhangjl\.venv_money\Scripts\python.exe`，不单独建环境、不安装新依赖。唯一例外：`apilot` 是双引擎交叉验证的可选验证依赖，仅可通过 `uv pip install --python C:\Users\zhangjl\.venv_money\Scripts\python.exe apilot` 装入 `.venv_money`，版本锁定在 `requirements-validation.txt`；主流程 `backtest`/`experiment`/`weekly-check` 及核心 `requirements.txt` 不依赖 `apilot`。
- 数据获取：`akshare` 后复权口径（`fund_etf_hist_em(…, adjust="hfq")`），本地 CSV 缓存于 `data/`，已有缓存非强制刷新不覆盖。
- 根目录不放 Python 脚本；项目代码放 `quant_lab/`。在根目录使用 `python -m quant_lab` 作为统一入口，不写调整 `sys.path` 的启动脚本。
- 验证命令：`python -m pytest -q` → `python -m quant_lab backtest` → `python -m quant_lab weekly-check --equity <e> --bond <b>`。验证实验用 `python -m quant_lab experiment`。

## 回测硬约束
- 严禁未来函数：T 日收盘算信号，强制 T+1 日执行调仓，禁止同日收盘成交。
- 交易摩擦必须建模：双边佣金 0.0002、滑点 0.0005（见 `quant_lab/config.py`），所有买卖扣真实成本。
- 两只标的（510300/511010）按共同交易日 Inner Join 对齐。
- 新增策略必须同周期跑对照组（Buy & Hold 100% 510300、Static 60/40）并做参数敏感性扫描，要求"参数高原"防过拟合。
- 指标统一由 `quant_lab/engine/metrics.py` 输出（CAGR/MaxDD/Calmar/Sharpe/最长水下/总成本/调仓次数），不各处散算。

## 改动边界
- `data/` 下 Golden Dataset 冻结版本不修改、不覆盖；报告产物写 `reports/`。
- 修改引擎/指标逻辑时，`tests/test_engine.py` 的资金守恒、零费率对照、无未来函数校验必须保持通过，不许弱化断言。
- 信号命令及影子观察只读，只输出建议，不下单、不写持仓数据。
- 实盘熔断规则（回撤超压力测试最大回撤 1.2 倍即停）只读执行，不改判定阈值。
