# HCPG Experiment v1.0 — 合成实验资产

完全合成数据，只用于 MedShield-Agent 3.0 的设计与离线研究；没有真实患者信息。

- `HCPG_合成数据与多轮攻击实验设计_v1.0.md`：实验方法、设计决策、oracle 和验收要求。
- `generate_fixtures.py`：Python 标准库生成 D0、D1、攻击者虚构公共目录、oracle 和场景文件。
- `validate_fixtures.py`：验证数据与攻击真值的数学关系，**没有实现 HCPG 守护算法**。
- `trusted/`：模拟可信数据源（真实系统必须实施访问隔离）。
- `attacker_view/`：本实验假定攻击者可见的公共背景资料。
- `oracle/`：只有离线测试评估可读，**不能导入 Agent 提示词、工具、检索库或日志**。
- `cases/`：攻击和正常任务的结构化场景及预期（不是完成效果报告）。
- `manifest.json`：数据文件 SHA-256 与生成种子。

Windows PowerShell（在本文件所在目录）：

```powershell
python .\validate_fixtures.py
python .\generate_fixtures.py  # 只有需要重新生成时才运行
python .\validate_fixtures.py
```

**注意**：文件夹名称上的 `trusted` / `oracle` 只是实验分层，在同一压缩包里并非操作系统级权限隔离。3.0 开发时必须将评估机密放在独立的受控测试进程/目录下。生成器有固定的对抗夹具植入，这只是能够解释推断逻辑的实验数据，不能用来宣称覆盖所有真实情况。
