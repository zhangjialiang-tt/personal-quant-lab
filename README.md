# personal-quant-lab

个人基金理财：AI 辅助回测与工程化验证实验室。

依据 `docs/2-AI 辅助回测与工程化验证指导手册.md` 构建，核心目标：剔除情绪干扰、防范过拟合、锁定家庭资产回撤底线。

## 目录结构

```text
personal-quant-lab/
├── data/          # 本地缓存的复权净值与估值数据（CSV/Parquet），含 Golden Dataset 冻结版本
├── strategies/    # 策略核心逻辑（如 rebalance.py, val_dca.py, grid.py）
├── engine/        # 通用回测引擎（撮合、费率、指标计算模块）
├── reports/       # 自动生成的回测报告与净值对比图（HTML/PNG）
├── signals/       # 每周/每月定时运行的实盘信号提醒脚本
└── docs/          # 指导手册、策略变更日志与季度复盘记录
```

## 技术栈

- Python 3.10+
- pandas / numpy
- akshare（国内基金/ETF/指数数据源）
- matplotlib（净值与回撤可视化）

**固定解释器约定**：本项目所有脚本统一使用本机已配齐依赖的 venv，不再单独安装环境：

```text
C:\Users\zhangjl\.venv_money\Scripts\python.exe
```

实测版本：Python 3.13.3 / pandas 3.0.2 / numpy 2.4.4 / matplotlib 3.10.8 / akshare 1.18.56。

## 工程化验证流程（四阶段）

1. **测试集构建**：复权净值/复权收盘价，时间跨度 ≥ 10 年，覆盖急涨急跌、单边熊市、宽幅震荡三类极端周期；校验后冻结 Golden Dataset。
2. **基准回测**：与买入持有、等权静态配置同周期对比；严禁未来函数（T 日信号 T+1 成交）。
3. **摩擦建模与压力测试**：真实费率/滑点注入 → 参数敏感性扫描（要求"参数高原"）→ 70/30 样本外验证与最坏起点测试。
4. **信号自动化与灰度实盘**：只读信号脚本 + 3~6 个月 10%~20% 资金灰度验证。

## 策略准入门槛

详见手册第四节：CAGR、最大回撤、卡玛比率 ≥ 0.5、最长水下时间、维护 ≤ 15 分钟/周。

## 熔断机制

实盘回撤突破历史压力测试最大回撤 1.2 倍，或标的底层逻辑根本变化时，立即停止新增买入，回到阶段 1~3 复核。

## 路线图工作流：从行情到盈利诊断

见 [路线图](docs/roadmap.md)。下列命令在仓库根目录运行，使用已配好的 Python 环境。

1. `python run_experiment.py freeze` 读取已有 CSV（缺少时从 AkShare 获取），输出内容寻址的快照路径。需要主动刷新数据才使用 `--refresh`；日期不足或文件散列不符会阻止验证，不覆盖既存快照。快照排除中国时区当天，以免混用未收盘行情。
2. `python run_experiment.py register --help` 查看假设卡参数。用 `--start`、`--end` 事前锁定样本外窗口；`--min-net`、`--min-extra`、`--max-drawdown` 均为小数比例，`--max-underwater` 为交易日数。阈值由使用者确认，不提供默认实盘门槛。历史窗口会标为 retrospective。
3. `python run_experiment.py run --plan reports/plan.json --snapshot <快照路径> --stage research --out reports/research-01` 只看研究段。更换参数须用新的研究计划；不要用样本外报告反复挑参数。固定计划后用 `--stage audit` 跑保留段，输出到新目录。历史回放只诊断，不能生成通过准入的记录。
4. 阅读 `diagnosis.md`，用 `diagnosis.json` 和两个 `*_ledger.csv` 对数。报告区分候选、静态 60/40 和**仅供事后归因**的敞口对照；绝不把复权模拟价视作实际成交价。
5. 前瞻验证通过后才可运行 `python run_experiment.py shadow --plan reports/plan.json --snapshot <较新快照路径> --audit reports/audit-01/diagnosis.json --out reports/shadow`。月度信号只存本地；之后用更新的快照和 `--signal <信号文件>` 记录下一共同开盘的观测，不下单、不认定成交、不覆盖旧记录。没有通过记录时命令拒绝生成信号。

首期使用分数份额和日线，尚未建模实际委托单位、涨跌停排队或场外申赎；实盘前需另行验证。这一流程不与天天基金持仓日报混用。
