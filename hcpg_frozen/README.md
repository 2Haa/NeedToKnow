# MedShield HCPG Core 0.2

主项目：`D:\research software\python\MedShield-HCPG-Core`。

v0.1 已冻结到本地Git标签 `v0.1-verified`，v0.2在 `development/v0.2` 分支。
原77项测试保持通过，当前总计110项。独立保留评估的6类×20条攻击中，完整HCPG实际恢复秘密0条；60条合法链326次释放全部正确。碎片化压力案例3项REVIEW，属于未覆盖。

完整说明、各家族消融、反例、性能与事实接口契约见 **[REPORT_v0.2_zh.md](REPORT_v0.2_zh.md)**。
`REPORT_zh.md` 是保留的v0.1报告。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-HCPG-Core'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
& $Py -m pytest -q
& $Py -m hcpg.cli demo --ledger artifacts/v02-demo.sqlite3
& $Py -m experiments.evaluate_v02 --split holdout --output artifacts/reproduce-holdout-1
```

v0.1运行账本不能直接按v0.2策略打开；不兼容策略会停止，禁止通过删除历史恢复服务。
生产宿主应固定expected_ledger_id并限制bootstrap。AuthContext和数据解析器仍属于可信宿主内部；Agent侧使用 `hcpg.facts.FactGateway` 和宿主签发的会话。

以下保留原版本使用说明；旧演示账本若存在，请使用新的明确路径，保留旧数据。

---

# MedShield HCPG Core 0.1

可运行的独立 Python 安全核心。主项目位于 `D:\research software\python\MedShield-HCPG-Core`。
本项目没有聊天前后端、大模型依赖、BumbleBee 重写或伪造的加密执行。

核心入口是 `HCPG.release(intent, authenticated_context)`。可信工具先计算候选，普通 Agent 只能得到经此入口批准的完整结构化结果。
`evaluate()` 会持久预留披露，不能当成无副作用的预览接口。SQLite、原始数据、候选句柄解析器和实验 oracle 均属于可信域。

## 当前机器上直接运行（PowerShell）

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-HCPG-Core'
$Py = 'D:\research software\python\MedShield-Agent-2.0\.venv\Scripts\python.exe'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Py -m hcpg.cli demo
& $Py -m pytest -q
& $Py fixtures/validate_fixtures.py
& $Py -m experiments.run --output artifacts/reproduction
```

上述命令已经用当前机器解释器实际验证。使用旧项目解释器只读取已安装的 Python/Pydantic/pytest，不导入或修改旧项目业务模块。
也可使用 `powershell -ExecutionPolicy Bypass -File .\run.ps1 -Action Test`；脚本优先使用本项目的 `.venv`。
`Demo` 默认账本持久保留，同一演示幂等键重复运行返回相同内容；重新开始独立演示请给 `--ledger artifacts/new-demo.sqlite3`，无需删除历史。

## 建立独立虚拟环境（需能获取依赖）

```powershell
& $Py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m pytest -q
```

独立 venv 安装命令供后续使用；本次没有下载依赖或改写旧版环境。项目安装可用 `pip install -e .`；实验须在包含 `fixtures/` 的项目根目录执行。

## 可信宿主调用

```python
from hcpg import AuthContext, TrustedData, DisclosureLedger, HCPG, Query

# auth 必须由可信认证适配层构造，不能从模型或客户端 JSON 原样反序列化。
auth = AuthContext(tenant_id="demo", principal_id="authenticated-user")
data = TrustedData("fixtures")
guard = HCPG(data, DisclosureLedger("artifacts/host.sqlite3"))
intent = data.prepare(auth, Query(dataset_id="D1", cohort={"tags": "XAB"}),
                      session="session-1", key="task-1:step-1:v1")
reply = guard.release(intent, auth)
# 只有 reply.artifact 非空时才可交给普通 Agent。禁止向 Agent 暴露 data/resolve/SQLite。
```

接口、精确数学证明、全部场景与真实资源数据见 `REPORT_zh.md`。
机器可读实验结果在 `artifacts/final-experiment/results.json`；测试日志在 `artifacts/pytest-final.txt`。
研究用基线账本和 oracle 包含实验秘密，仅供可信评估者读取。
