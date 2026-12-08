# NeedToKnow — 全生命周期隐私推理保护（PTI）纵深防御架构

2026 福建省大学生数据安全大赛（定向命题二：人工智能技术中的数据安全风险解决方案）团队协作仓库。

## 目录结构

- `medshield_execution/`：主工程源码（盲化调度 Agent 控制面、受控输入/结果保险箱、Lite/Original 路由、`patient_finals.html` 决赛交互演示前端与 158 项自动化测试）
- `hcpg_frozen/`：冻结 P0 核心 **HCPG（Hybrid Compositional Privacy Guard，混合组合隐私守卫）** 源码与 110 项测试（协作期间请勿直接修改此目录）
- `benchmarks/server_15pairs_20261207/`：12/07 学院服务器 15/15 正式配对实测原始数据与 [服务器15对验收报告.md](benchmarks/server_15pairs_20261207/服务器15对验收报告.md)
- 根目录 `.docx`：比赛申报书与原创性声明等文档模板

## 团队统一核心实测口径

- **算中提速与精度对齐（12/07 学院服务器 15/15 正式配对，同机两进程）**：Lite 路由优化 **15/15 全胜**，SPU 中位耗时 `74.13 s → 45.95 s`（**-38.0%**），双向通信 `576.2 MiB → 479.8 MiB`（**-16.7%**），30 次冷启动分类与转人工决策 **100% 一致**（误差 `< 0.029 < 0.05`）。
- **物理双机隔离验证（12/02 独立跨网冒烟）**：物理两机百兆直连可运行（`344.31 s → 202.25 s`）。
- **算后防拼图（HCPG）**：8 对象 × 3 轮消融唯一泄露率 `100% → 0%`（保留 `66.7%` 合法业务）；`hcpg_frozen` 保留集 6 类 120 条盲测攻击链秘密恢复 `0/120`。

## 本地测试与前端预览

```powershell
# 运行主工程 158 项测试（需先准备 Python 3.12 环境与依赖）
$env:HCPG_ROOT = (Resolve-Path .\hcpg_frozen).Path
cd .\medshield_execution
python -m pytest orchestration/tests -q
```

仅预览前端 4 大视图（含内置极速演示与 4 张 ECharts 实测图导出）：直接用浏览器打开 `medshield_execution/patient_model/patient_finals.html` 即可（全离线可用）。
