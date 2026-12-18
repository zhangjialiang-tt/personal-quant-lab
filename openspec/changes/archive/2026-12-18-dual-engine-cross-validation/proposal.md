# Proposal

## Why

在股票与基金量化研究中，两类系统性错误会让人误以为策略能赚钱：**数据错误**（行情缺失、复权错误、分红处理错误）与**计算错误**（未来函数、资金重复使用、交易成本遗漏、收益计算错误）。目前 `personal-quant-lab` 只有单一数据源（AkShare／东方财富后复权）与单一自研回测引擎；仅靠单引擎自检无法完全排除记账或撮合逻辑中的隐性偏差，且单一数据源存在未知历史修正风险。

通过保留现有自研引擎为主研究与决策系统，引入开源的 `apilot`（AlphaPilot，Apache-2.0）作为独立第二回测引擎并分两阶段构建双数据源＋双引擎的 A/B/C/D 四组控制变量交叉验证体系（验证引擎时锁死同一份数据，验证数据时锁死同一个引擎），可以在不破坏既有 T+1 开盘成交硬约束与盈利验证体系的前提下，逐级暴露并定位计算偏差与数据偏差。

> 边界说明：即使双引擎回测结果完全一致，也只增强对历史计算正确性的信心，不等于盈利已经验证；策略能否赚钱仍须以扣除真实成本后的样本外净收益、风险约束及相对可比基准的超额收益为准。

## What Changes

- **第一阶段｜双引擎交叉验证（固定 Golden Dataset）**：
  - 通过 `uv` 将 `apilot` 作为**可选验证依赖**安装至现有 `C:\Users\zhangjl\.venv_money\Scripts\python.exe`（主流程 `backtest` / `experiment` / `weekly-check` 不强依赖 `apilot`），并同步更新 `AGENTS.md` 与依赖说明。
  - 构建薄适配层接入 `apilot`：不修改 `apilot` 内部核心记账核，通过受控输入构造与执行时机／参数适配，将 `apilot` 对齐到本仓硬约束（T 日收盘出信号、T+1 日开盘成交、双边单边万七综合摩擦、现货无杠杆／零资金费、处理 `$10` 最小调仓门槛与自研 `1` 元门槛的差异），并将无法完全消除的公式差异显式登记为可审计容差白名单。
  - 为自研引擎补充只读逐级追溯轨迹（涵盖每日信号、成交明细、逐日现金与持仓、逐日总资产与统一指标），不改变 `Backtester.run()` 现有返回值、撮合行为或 `tests/test_engine.py` 既有断言。
  - 实现 6 级逐级交叉校验器，在仓库现有冻结快照（Golden Dataset）上依次核验 3 个策略：**Buy & Hold 100% 510300**、**Static 60/40**、**126 日月频趋势策略**，逐级对比：
    1. 每日买卖信号
    2. 实际成交日期及价格
    3. 成交数量及交易成本
    4. 每日现金余额与持仓
    5. 每日账户总资产
    6. 最终净收益、最大回撤及相对基准超额收益
  - 在统一入口 `python -m quant_lab` 下新增交叉验证子命令，将结构化对比结果与诊断报告输出至 `reports/`。
- **第二阶段｜AlphaPilot 第二数据源核查与四组矩阵实验**：
  - 建立 AlphaPilot A 股数据准入核查流程（Go/No-Go Gate），逐项核实三项前提：是否覆盖 `510300`/`511010` 场内 ETF、是否提供完整历史分红／拆分事件以合成后复权口径、能否确认与东方财富的上游独立性，并记录与 `DATA_CHANGELOG.md` 已知历史修正日期的交叉核对结果。
  - 明确工具分工边界：AkShare 为主行情渠道，`ttskill` 仅作基金净值与分红事件辅助核查（因 ETF 场内价与单位净值存在折溢价且未证实独立上游，不作独立行情认证），AlphaPilot 为第二引擎与候选第二数据源，`personal-quant-lab` 为主研究与决策系统。
  - 在准入通过时，提供 AlphaPilot 原始行情＋分红／拆分事件到统一后复权快照格式的转换与冻结能力（不覆盖现有 `data/` Golden Dataset），并支持运行完整的 **A/B/C/D 四组控制变量矩阵**（A: AkShare+自研、B: AkShare+apilot、C: AlphaPilot+自研、D: AlphaPilot+apilot）及 A-B / A-C / B-D / C-D 四向对比诊断。若准入不通过或缺失凭据／标的，则如实输出「证据不足／准入未通过」报告并优雅止步于第一阶段（A/B 组），绝不改口径硬凑结论。

### Out of Scope

- 不替换自研 `Backtester` 主引擎，不改写现有实盘熔断规则与 M1/M2 准入门槛。
- 不修改或覆盖 `data/` 下已冻结的 Golden Dataset 快照。
- 不实现自动下单、券商接入或把 `ttskill` 改造为主行情源。
- 不为第二阶段在无官方凭据时尝试绕过 AlphaPilot 登录或访问控制。

## Capabilities

### New Capabilities

- `dual-engine-adapter`: 统一回测轨迹契约、`apilot` 薄适配层（T+1 开盘成交、摩擦费率、门槛与零资金费对齐，保留其独立记账核）以及自研引擎只读 6 级追溯轨迹导出。
- `engine-cross-validation`: 同数据双引擎 6 级逐级交叉校验、容差判定与偏差归因（涵盖 Buy & Hold 100% 510300、Static 60/40、126 日月频趋势策略）、CLI 命令入口及 `reports/` 诊断报告产物。
- `alphapilot-data-verification`: AlphaPilot 第二行情源三项准入核查门禁、未复权价＋分红／拆分事件后复权合成与只读快照冻结、同引擎双数据源比对，以及 A/B/C/D 四组控制变量交叉矩阵编排与降级处理。

### Modified Capabilities

<!-- 无既有 OpenSpec 能力发生 spec 级需求变更 -->

## Impact

- **代码结构**：预计在 `quant_lab/` 下新增交叉验证与适配模块（如 `quant_lab/cross_validation/` 或对应子模块）及 CLI 子命令注册（`quant_lab/__main__.py`、`quant_lab/commands/`）；最小化只读扩展 `quant_lab/engine/backtester.py` 或旁路追踪器以导出每日现金与持仓（需同步评估 `quant_lab/research.py` 中 `SOURCE_FILES` 与 `source_id()` 的稳定性影响）。
- **数据与产物**：不修改既有 `data/snapshots/` 冻结快照；新增的第二数据源冻结快照与隔离目录互不覆盖；所有交叉校验 JSON／Markdown 报告写入 `reports/`。
- **依赖与文档**：向现有 `.venv_money` 环境通过 `uv` 安装可选依赖 `apilot`；主入口不引入对 `apilot` 的硬导入依赖；同步更新 `AGENTS.md` 与 `requirements`（或新增 `requirements-dev.txt`／可选依赖说明）以记录该环境约定变更。
- **测试**：保持 `tests/test_engine.py`、`tests/test_roadmap.py`、`tests/test_cli.py` 既有测试与断言完整通过，并新增适配层、6 级比对器、准入门禁与四组矩阵的单元与回归测试。
