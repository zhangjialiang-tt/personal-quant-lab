# Design

## Context

参见 `proposal.md` 的背景与目标。当前仓库具备以下既定实现与约束：

- **主引擎与指标**：`quant_lab/engine/backtester.py` 实现逐日回测（T 日收盘调用 `weights_fn` 出信号、T+1 日开盘按 `opens` 估值与撮合、双边佣金万二＋滑点万五、1 元最小调仓门槛、输出 `equity` / `total_cost` / `rebalance_count` / `bt.ledger` / `bt.weights`）；指标统一由 `quant_lab/engine/metrics.py` 输出。
- **预注册身份约束**：`quant_lab/research.py` 通过 `SOURCE_FILES`（包含 `engine/backtester.py`）计算 `source_id()` 以锁定策略与引擎版本。改动 `engine/backtester.py` 会改变 `source_id()`。
- **冻结数据基线**：`quant_lab/market_data/snapshot.py` 已实现内容寻址（SHA-256）只读快照，仓库 `data/snapshots/95a63910309f398eb86088a5b25e4b7d4896fd27e7a2279ccdef936b108f0c87` 已冻结 `510300`/`511010`（2014-01-02 至 2026-12-17，各 3151 行，AkShare `hfq`）。
- **环境约束**：统一解释器为 `C:\Users\zhangjl\.venv_money\Scripts\python.exe`（Python 3.13.3，当前无 `pip`，系统已安装 `uv`）；`apilot` 尚未安装。
- **第二引擎已知差异（基于 AlphaPilot `22e1437` 源码核查）**：`backtest.py` 第 142–160 行在同一时间槽算权重并成交，`engine.py` 第 259–265 行按当前 bar 的 `close` 估值成交，默认单边 `friction_rate=0.0003`，含 `$10` 最小调仓门槛与永续合约参数，且平台 A 股数据为未复权价（拆分/分红事件单独存放，需通过官方插件登录下载）。

## Goals / Non-Goals

**Goals:**
- 在**不修改主引擎核心撮合逻辑及 `source_id()`** 的前提下，为自研引擎补齐 6 级完整只读追溯轨迹。
- 在**不修改 `apilot` 内部记账核**的前提下，通过薄适配层精确对齐 T+1 开盘成交、现货无杠杆、零资金费与统一单边摩擦。
- 构建 6 级逐级比对器与容差分类模型，杜绝“中间步骤双向抵消导致期末收益碰巧一致”的假通过。
- 构建 Phase 2 准入门禁、后复权合成冻结与 A/B/C/D 四组控制变量矩阵编排，并支持在无第二数据源时优雅降级为 Phase 1（A/B 组）。
- 将 `apilot` 隔离为可选验证依赖，零影响现有主命令与全部既有测试。

**Non-Goals:**
- 不重写或替换 `quant_lab/engine/backtester.py`，不改变 `Backtester.run()` 返回签名。
- 不修改 `data/snapshots/` 下的既有 Golden Dataset 快照。
- 不实现自动下单、不更改实盘熔断阈值、不将 `ttskill` 提升为独立行情验证源。
- 不绕过 AlphaPilot 官方登录流程获取受保护数据。

## Decisions

### Decision 1：自研引擎 6 级轨迹采用「零侵入旁路重建＋守恒自校验」

- **选择**：不修改 `quant_lab/engine/backtester.py`。在 `quant_lab/cross_validation/primary_adapter.py` 中：
  1. 用透明包装器包住策略 `weights_fn`，在每次调用时只读记录 `(signal_date, target_weights)` 以捕获 Level 1 信号；
  2. 执行原生 `Backtester.run(initial_capital)` 获取 `equity`、`total_cost`、`rebalance_count` 与 `bt.ledger`；
  3. 从 `initial_capital` 与 `bt.ledger`（逐笔 `filled`/`partial` 记录的 `execution_date`、`ticker`、`side`、`quantity`、`cash_after`）按日确定性重建 Level 4 每日收盘 `cash[d]` 与 `shares[d, ticker]`，并强制校验 `|cash[d] + sum(shares[d, t] * close[d, t]) - equity[d]| < 1e-8`。
- **理由**：
  - 彻底避免触碰 `quant_lab/engine/backtester.py`，从而保持 `research.py` 的 `source_id()` 稳定不变，且对 `tests/test_engine.py` 和 `tests/test_roadmap.py` 零回归风险。
  - 旁路重建附加了一层独立的“逐笔流水 ↔ 每日净值”守恒校验，一旦流水遗漏费用或现金记账异常，将在生成轨迹阶段立刻暴露。
- **已考虑的备选方案**：直接给 `Backtester` 增加 `self.daily_cash` / `self.daily_shares` 实例属性。因会改动 `SOURCE_FILES` 中的 `engine/backtester.py` 并引入不必要的主链耦合而放弃（仅当某边界情形无法从 ledger 唯一重建时再考虑小幅扩展并更新说明）。

### Decision 2：`apilot` T+1 开盘成交采用「日内双时间槽 Bar 映射」薄适配层

- **选择**：保持 `apilot` 核心账本算术原样不动，将每个对齐交易日 `d` 的日线数据映射为 `apilot` `Bars` 表中的两个有序时间槽（均设 `funding_rate = 0.0`）：
  - **开盘执行槽（`d 09:30:00`）**：`open = high = low = close = raw_open[d]`。策略在此槽读取前一交易日 `d-1` 收盘产生的目标权重；若当日所有相关标的开盘有效且 `tradable[d]` 为真，则向 `apilot` 提交该目标权重。`apilot` 按该槽 `close`（即 `raw_open[d]`）完成估值与成交。
  - **收盘估值与信号槽（`d 15:00:00`）**：`open = high = low = close = raw_close[d]`。策略在此槽不触发调仓（保持当前持仓），让 `apilot` 按 `raw_close[d]` 记录当日收盘现金、持仓与总资产；同时由同一套纯函数信号规则（与自研引擎共用）仅基于 `<= d` 的历史收盘价生成 `d` 日收盘信号，供 `d+1 09:30:00` 槽执行。样本最后一日的 `15:00:00` 信号因无后续 `09:30:00` 槽而自然保持 pending、不成交。
- **理由**：
  - 严格满足 T 日收盘出信号、T+1 日开盘成交、T+1 日收盘估值的全部约束，彻底解决 `apilot` 同 bar 收盘成交导致的未来函数高估（如 4.00→4.20→4.30 案例中精确复现 +2.38% 而非 +7.50%）。
  - 完全不 fork 或 monkey-patch `apilot` 核心账本计算，保留其作为独立第二引擎的验证价值。
  - 兼容 `apilot` “每根 bar 重执行、禁止跨 bar 存状态”的策略执行模型：策略在 `d 09:30:00` 槽只需根据 `d-1` 之前的确定性历史收盘价复算或查表读取目标权重（纯函数、无跨 bar 隐式状态）。
- **摩擦与最小调仓门槛处理**：
  - 摩擦：配置 `apilot` 的单边 `friction_rate = costs.commission + costs.slippage`（默认 `0.0007`）；同时支持以零费率（`0.0`）运行对照测试，先证明记账核精确一致。
  - 费用预留：保留原始信号，提交前用开盘持仓和现金计算买入预算。设单边费率 r，可用现金为当前现金加可执行卖出额 × (1−r)，按买入需求比例分配最多可用现金 / (1+r) 的新增买入额。未成交卖单不得计入回款。仅调整委托权重，成交、扣费与记账全部由 `apilot` 完成。现金透支超出浮点误差即失败。
  - 最小调仓门槛：安装 `apilot` 后首先核查 `$10` 门槛是否暴露为可配置参数；若可配置则对齐设为 `1.0`；若硬编码于 `apilot` 内部则不篡改其核心，而在适配层与容差表中显式记录任何名义金额落在 `(1.0, 10.0]` 区间的调仓订单，归类为 `DECLARED_MIN_NOTIONAL_BOUNDARY`。
- **已考虑的备选方案**：
  - 备选 A：简单将日线信号延迟 1 天送入日频 `apilot`。会被执行为 T+1 收盘成交，违背开盘成交约束，否决。
  - 备选 B：修改/patch `apilot` 源码使其读取次日 `open`。破坏独立第二引擎边界且维护脆弱，否决。

### Decision 3：统一 6 级轨迹数据结构与容差分级判定

- **模块布局**：新增 `quant_lab/cross_validation/` 包与 `quant_lab/commands/cross_validate.py`，在 `quant_lab/__main__.py` 注册 `cross-validate` 子命令：
  ```text
  quant_lab/
  ├── commands/
  │   └── cross_validate.py        # CLI: engine / gate / freeze-alphapilot / matrix
  └── cross_validation/
      ├── __init__.py
      ├── trace.py                 # NormalizedTrace 6 级数据结构与序列化
      ├── strategies.py            # 3 个标准策略定义（Buy&Hold 510300 / Static 60/40 / 126日趋势）
      ├── primary_adapter.py       # 自研引擎运行＋旁路 6 级轨迹重建＋守恒断言
      ├── apilot_adapter.py        # apilot 延迟导入＋双槽 Bar 映射＋6 级轨迹提取
      ├── comparator.py            # 6 级逐级比对器、容差表与首日偏差定位
      ├── alphapilot_data.py       # Phase 2 三项准入门禁、后复权合成与独立快照冻结
      ├── matrix.py                # A/B/C/D 四组控制变量矩阵编排与降级逻辑
      └── report.py                # JSON + Markdown 诊断报告生成（写入 reports/）
  ```
- **容差分类模型**：
  - 设两套预设容差档位：**零费率严格档**（验证核心记账与 T+1 撮合无误）与**含摩擦实务档**（允许经数学证明的费用拆项/预算公式二阶微小差异，预留费用后默认线性费率的理论预算差为零，另计浮点与数量步长误差）：
    - Level 1（信号）：日期集合完全一致，目标权重 `abs_diff <= 1e-9`。
    - Level 2（成交日与价）：成交日期严格一致；参考开盘价 `abs_diff <= 1e-9`；成交价在零费率下 `<= 1e-9`，含费率下区分“参考开盘价一致 + 滑点/费用口径声明差异”。
    - Level 3（数量与成本）：零费率下数量相对差 `<= 1e-7`、成本 `== 0`；含费率下数量与总成本在声明的公式差异上界内标注 `pass_with_declared_diff`，超界即 `fail`。
    - Level 4（逐日现金与持仓）：逐日校验最大绝对与相对偏差，定位首次偏离日期 `first_divergence_date`。
    - Level 5（逐日总资产）：逐日校验相对偏差，防止首尾抵消。
    - Level 6（汇总指标）：统一调用 `quant_lab/engine/metrics.py` 对双方 Level 5 净值曲线重算全部指标（CAGR、MaxDD、Calmar、Sharpe、UnderwaterDays、TotalCost、RebalanceCount，及趋势相对 Static 60/40 超额收益），确保指标差异绝非公式口径不一致导致。
  - **防抵消硬规则**：任一 Level 1–5 判定为 `fail` 时，即使 Level 6 收益率完全一致，策略总 verdict 必须为 `fail`。

### Decision 4：Phase 2 准入门禁、后复权合成与隔离快照

- **三项前置准入核查（`alphapilot_data.py`）**：
  1. **ETF 覆盖核查**：检查 AlphaPilot 本地已下载数据目录（由用户经官方插件登录后获取，工具不保存/读取敏感凭据）是否同时包含 `510300` 与 `511010` 及目标日期重叠度。
  2. **事件完整度核查**：检查对应标的的分红与拆分事件文件是否存在、日期与字段是否齐全；对比 `DATA_CHANGELOG.md` 记载的历史修正类别/日期（若提供本地副本或清单），记录潜在受影响日期。
  3. **上游独立性登记**：记录数据上游来源说明与可验证证据状态（`verified_independent` / `unverified` / `shared_upstream`）；若无法证实独立于东方财富，报告明确标注该局限而非标为已证实。
- **后复权合成与只读隔离**：
  - 将 AlphaPilot 未复权 OHLCV 与按除权除息日排序的分红/拆分事件合成为后复权序列（累计复权因子递推：`factor[t] = factor[t-1] * split_ratio * (prev_close / (prev_close - cash_div))`，以区间起点归一化或对齐基准日比例，合成后额外执行日收益率连续性体检并与 AkShare 逐日收益率做相关性/差异分布检查）。
  - 冻结快照写入隔离目录（默认 `data/snapshots_alphapilot/<sha256>/`），采用与 `market_data/snapshot.py` 同构的 SHA-256 内容寻址 manifest（新增 `provider: "AlphaPilot"`、`adjust: "hfq-synthesized"`、`corporate_actions_sha256`、`admission_gate` 摘要），绝不触碰或覆盖 `data/snapshots/` 下的既有 Golden Dataset。
  - `ttskill` 辅助核查字段（如外部核对的基金净值与分红事件）若附入报告，强制归入 `auxiliary_checks` 区块并附带免责说明（ETF 折溢价及未证实与东方财富上游独立性）。

### Decision 5：可选依赖管理与 `AGENTS.md` 同步

- **选择**：通过 `uv pip install --python C:\Users\zhangjl\.venv_money\Scripts\python.exe apilot` 安装至现有 `.venv_money`；核心 `requirements.txt` 保持不变，新增 `requirements-validation.txt` 锁定 `apilot` 版本；`apilot_adapter.py` 内延迟导入 `apilot`，并在缺失时抛出带安装指令的明确错误。同步更新 `AGENTS.md` 环境章节，声明 `apilot` 为唯一允许通过 `uv` 装入 `.venv_money` 的可选交叉验证依赖。
- **理由**：尊重用户对统一 `.venv_money` 解释器的选择，同时保障主流程零额外硬依赖，不影响既有 CI/单测。

## Risks / Trade-offs

- **[Risk] `apilot` PyPI 安装版本与文稿核查的 `22e1437` 源码在 API 签名或行为上存在版本差异** → Mitigation：实现 Phase 1 首步即在 `.venv_money` 安装后探查实际 `apilot` 版本、公共 `Bars` / `Strategy` / `backtest` API 及 `$10` 门槛可配置性，并锁定 `requirements-validation.txt` 版本号，编写离线单元测试固定适配层契约。
- **[Risk] 日内双槽 Bar 构造可能触发 `apilot` 内部日频假设（如年化因子、时间戳唯一性或资金费频率）** → Mitigation：显式设 `funding_rate = 0.0`；Level 6 绩效指标绝不直接采用 `apilot` 内置指标，而是统一抽取 `15:00:00` 收盘净值序列送入本仓 `quant_lab/engine/metrics.py` 计算；若 `apilot` 对时间戳格式有特殊要求，在实测适配任务中用合成跳空案例（4.00→4.20→4.30）做红绿验证。
- **[Risk] 自研引擎与 `apilot` 在「现金不足买单按比例分池 + 佣金/滑点拆分」与「单一 `friction_rate`」间存在微小公式差异，导致误报或过度放宽容差** → Mitigation：强制同时运行「零费率对照（严格 `< 1e-7` 容差）」与「默认万七费率对照（显式推导并记录公式差异上界）」；先通过零费率证明记账核完全等价，再把含费率差异精确归因到成本公式而非记账 bug。
- **[Risk] Phase 2 实测发现 AlphaPilot 数据未覆盖场内 ETF `510300`/`511010`，或用户暂未配置官方插件凭据** → Mitigation：设计显式 Go/No-Go 准入门禁与降级路径；未通过时输出完整的核查证据报告并自动止步于 Phase 1（A/B 组），不阻塞第一阶段验收，也不伪造 C/D 组结论。
- **[Risk] 修改自研引擎引发 `research.py` `source_id()` 变动** → Mitigation：优先采用 Decision 1 的零侵入旁路轨迹重建，保持 `quant_lab/engine/backtester.py` 字节级不变；全部既有 `tests/test_engine.py`、`tests/test_roadmap.py`、`tests/test_cli.py` 作为必过回归门禁。

## Migration Plan

1. **环境准备**：使用 `uv pip install --python C:\Users\zhangjl\.venv_money\Scripts\python.exe apilot` 安装并固定版本到 `requirements-validation.txt`，更新 `AGENTS.md` 环境说明。
2. **Phase 1 实施与验证**：落地统一 6 级轨迹契约、自研旁路适配器、`apilot` 双槽适配器、6 级比对器、`cross-validate` CLI 与报告生成器；先在合成跳空/零费率/抵消错误单测上验收，再在冻结 Golden Dataset（`data/snapshots/95a63910309f398eb86088a5b25e4b7d4896fd27e7a2279ccdef936b108f0c87`）上跑通三策略（Buy & Hold 510300、Static 60/40、126 日趋势）双引擎实测。
3. **Phase 2 准入与矩阵实施**：落地 AlphaPilot 数据准入门禁、后复权合成冻结器与 A/B/C/D 矩阵编排器；使用合成 AlphaPilot 数据夹具完成自动化端到端测试；随后针对真实 AlphaPilot 插件导出数据执行准入核查，若通过则运行完整 A/B/C/D 矩阵，若不通过则归档准入结论报告。
4. **回滚策略**：本次改动高度模块化且隔离于 `quant_lab/cross_validation/` 与新增 CLI 子命令；如需回滚，只需移除新增模块、还原 `quant_lab/__main__.py` 注册项与 `AGENTS.md` 文档行，不影响任何既有数据与核心回测代码。

## Open Questions

- AlphaPilot 官方 A 股数据集经用户登录插件下载后，实际本地文件格式（Parquet/CSV 字段命名、时间戳精度、分红/拆分表结构）以及是否包含场内 ETF `510300`/`511010`，需在 Phase 2 准入核查任务中现场确认；解析器设计预留清晰表映射适配口，不改变三项准入门禁、快照格式或四组矩阵契约。
- `apilot` 已发布 PyPI 包中 `$10` 最小调仓门槛是否可通过参数关闭或配置，需在 Phase 1 安装后第一时间探查；无论是否可配置，均已由 `dual-engine-adapter` 规格中的“对齐或显式登记边界差异”双路径覆盖。
