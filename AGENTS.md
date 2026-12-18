# personal-quant-lab AGENTS.md

个人基金理财回测与工程化验证实验室。规范单源为 `docs/2-AI 辅助回测与工程化验证指导手册.md`，README 为快速入口；本文只写 agent 协作的硬约束，不写易变任务状态。

## 环境与运行
- 统一解释器：`C:\Users\zhangjl\.venv_money\Scripts\python.exe`，不单独建环境、不安装新依赖。
- 数据获取：`akshare` 后复权口径（`fund_etf_hist_em(…, adjust="hfq")`），本地 CSV 缓存于 `data/`，已有缓存非强制刷新不覆盖。
- 验证命令：`pytest tests/test_engine.py` → `python run_backtest.py` → `python signals/weekly_check.py --equity <e> --bond <b>`。

## 回测硬约束
- 严禁未来函数：T 日收盘算信号，强制 T+1 日执行调仓，禁止同日收盘成交。
- 交易摩擦必须建模：双边佣金 0.0002、滑点 0.0005（见 `config.py`），所有买卖扣真实成本。
- 两只标的（510300/511010）按共同交易日 Inner Join 对齐。
- 新增策略必须同周期跑对照组（Buy & Hold 100% 510300、Static 60/40）并做参数敏感性扫描，要求"参数高原"防过拟合。
- 指标统一由 `engine/metrics.py` 输出（CAGR/MaxDD/Calmar/Sharpe/最长水下/总成本/调仓次数），不各处散算。

## 改动边界
- `data/` 下 Golden Dataset 冻结版本不修改、不覆盖；报告产物写 `reports/`。
- 修改引擎/指标逻辑时，`tests/test_engine.py` 的资金守恒、零费率对照、无未来函数校验必须保持通过，不许弱化断言。
- 信号脚本（`signals/`）只读，只输出建议，不下单、不写持仓数据。
- 实盘熔断规则（回撤超压力测试最大回撤 1.2 倍即停）只读执行，不改判定阈值。
