# personal-quant-lab

**终极目标：在股票和基金交易上赚钱。** 本项目用可复现的回测检验：一条交易规则扣除成本后，能否比简单基准多赚，并且不突破风险边界。回测、出图和自动化是验证手段，不是盈利证明。

第一期只研究低频、只做多的场内 ETF，暂不做个股、场外基金或自动下单。现有 510300／511010 是研究用标的，不是实盘推荐。天天基金日报诊断已有持仓，本仓库验证交易规则，两条流程不混用。

## 当前结论

首个候选是**用月频趋势调节权益仓位**。以静态 60/40 为主对照，在 2023-01-03 至 2026-12-17 的历史回放中，候选扣费后收益 **+7.43%**，基准 **+11.42%**，候选少赚 **4.00 个百分点**（按未四舍五入数值计算）；双倍成本下少赚 **4.73 个百分点**。这不是事前注册的前瞻验证，候选尚未准入，影子运行没有启动。

**下一步：先定位这条规则为什么少赚。** 在同一份冻结行情上找出相对基准拖累最大的 3 段，将仓位、调仓时间和标的表现对齐；做零成本对照区分交易成本与持仓时点的影响；同时比较回撤和水下时间。结果只需回答：该淘汰、只保留为防守候选，还是有具体机制值得登记新假设。已看过的区间不能再次当作盲测。

## 快速开始

在仓库根目录使用现有 Python 3.10+ 环境，无需安装仓库本身或配置 `PYTHONPATH`。已有环境缺少依赖时可按 `requirements.txt` 补齐；Windows 上可用已配好的 `C:\Users\zhangjl\.venv_money\Scripts\python.exe` 替代下文的 `python`。

```text
python -m quant_lab --help
python -m quant_lab backtest
python -m quant_lab experiment --help
python -m quant_lab weekly-check --equity 6000 --bond 4000
python -m pytest -q
```

`backtest` 跑基准与参数扫描并出图；`weekly-check` 只按手工输入的股债市值计算偏离，不获取持仓、不下单。已移除旧的根目录脚本入口，请同步更新本地运行命令或定时任务。

## 盈利验证流程

1. **冻结行情**：`python -m quant_lab experiment freeze`。优先用本地缓存，缺失才取数；显式传 `--refresh` 才刷新。快照排除中国时区当天，保存后用内容散列校验，不覆盖原快照。记下命令输出的快照路径。
2. **登记假设**：`python -m quant_lab experiment register --help`。开始前确定计划文件、样本外日期窗口、回看期、最低净收益、相对基准最低增益、最大回撤和最长水下时间。收益与回撤阈值用小数比例，水下时间用交易日。不提供默认实盘门槛。
3. **跑诊断**：`python -m quant_lab experiment run --plan reports/plan.json --snapshot <快照路径> --stage research --out reports/research-01`。固定计划后，另用 `--stage audit` 评估保留段，输出到新目录。读 `diagnosis.md` 看结论，用 `diagnosis.json` 和 `*_ledger.csv` 追查。敞口接近的静态对照只用于事后归因，不是可交易的盲测基准。
4. **影子观察**：只有事前注册的前瞻评估通过，`python -m quant_lab experiment shadow --help` 对应的只读工作流才允许记录信号和下一共同开盘观察。历史回放不能放行，也不会触发交易。

成交为复权日线模拟，使用分数份额，未覆盖真实委托单位、涨跌停排队和场外申赎。预注册计划绑定源码指纹；旧布局的计划在对应版本复跑，不修改旧指纹绕过检查。完整里程碑见 [路线图](docs/roadmap.md)，验证原则见 [指导手册](docs/2-AI%20辅助回测与工程化验证指导手册.md)。

## 仓库结构

```text
quant_lab/
  __main__.py    统一命令入口
  commands/     参数解析和命令分发
  engine/       撮合、费用、绩效指标
  market_data/  行情读取、对齐、冻结快照
  strategies/   再平衡与趋势规则
  research.py   计划、验证和影子观察
  reporting.py  净值与回撤图表
  config.py     研究参数
tests/          引擎、实验和命令行回归
docs/           路线图、指导手册和历史档案
data/           本地行情与快照（不入 Git）
reports/        本地计划、报告与影子记录（不入 Git）
```
