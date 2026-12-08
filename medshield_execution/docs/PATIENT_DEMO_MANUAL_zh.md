# MedShield 患者私密分类运行手册

本文面向第一次接手项目的同学。当前可复现的是“合成患者输入 → 真实 BumbleBee BERT 分类 → 患者自见 → 单独授权 → 指定接收方领取类别 → 撤回后阻止再次领取”的本机演示。它不是医疗诊断系统，也不是已经开放给普通 Agent 自动路由的生产能力。已有 GPT-2 演示继续保留，不能当作 BERT 分类实验。当前新措辞正常请求仅 15/20 分类正确，macro-F1 0.6732 未达到预登记门槛，因此不能将本演示作为已经合格的生产分类服务。原数值近似配置在五类向量中仅 2/5 通过；已保留失败证据。修正后的 exp8 配置在相同五类输入的 Original/Lite 共十次验证中全部通过，最大分数误差 0.012637，未放宽 0.05 门槛。默认演示已切换到修正配置，但这不等于所有输入和模型质量都已合格。

## 一 先认识几个位置

项目根目录是 `D:/mju/福建省大学生数据安全大赛`。下文命令从这里执行。

| 内容 | 位置 |
| --- | --- |
| 本次可追踪开发源码 | `04_源码与实验工程/medshield_execution` |
| 不改动的历史快照 | `04_源码与实验工程/medshield_source` |
| 冻结 P0 核心 | `04_源码与实验工程/hcpg_frozen` |
| Python 测试环境 | `06_临时与缓存/medshield-test-env` |
| 本机模型与训练头 | `04_源码与实验工程/model_candidates/rbt3` |
| 患者服务私有数据 | `06_临时与缓存/patient_demo_private_v1` |
| 本轮原始证据 | `output/收尾执行_20261109` |
| Ubuntu 模型 | `/mnt/medshield-data/models/rbt3` |
| Ubuntu 分类头和实验 | `/mnt/medshield-data/experiments/service_v1` |
| Ubuntu 每次计算的私有目录 | `/mnt/medshield-data/jobs/<作业编号的 SHA256>` |

私有数据目录内含访问令牌、输入份额、分类结果与账本，不属于源码交付包。不要上传或提交该目录。访问令牌位于 `access_PRIVATE.json`，只在自己的电脑上打开读取。

## 二 一句话输入后发生了什么

例如输入“我想预约明天的门诊”：

1. 患者在独立的 8503 页面输入，不经过普通 Agent 的聊天接口。这个输入端本身属于受信边界，能够看到原文。
2. 可信端使用已固定版本的 tokenizer 把句子变成编号，补到 32 个位置；超长拒绝，不悄悄截断。
3. 每个编号拆成两份模 65536 的随机加法份额。任意一份本身不表示原编号。输入份额的环大小不是 CHEETAH 的密码安全强度，也不是把定点精度降低到 16 位。
4. 普通控制任务只携带输入句柄、模型版本、计划摘要与任务编号。两方分别接收自己的份额，在 SPU 内显式按模 65536 合并成秘密张量并进行计算。
5. BERT 编码器和已经训练的线性头得到五个分数。可信结果端按固定阈值决定服务类别；置信度不足则转人工。
6. 计算完成只允许患者本人查看。接收方必须另外获得患者同意，而且接收方身份和用途必须吻合。
7. 分享前在账本中先记为“可能已披露”，然后返回类别。这样即使网络响应丢失，系统也不会忘记接收方可能已经拿到的信息。撤回授权阻止新的领取，不能收回已经披露的内容。

本机演示有一个明确限制：受信测试驱动为了做 CPU 对照，能够重构合成 token；两个计算方也运行在同一台虚拟机内。不能把它描述成已经完成跨医院隔离部署。

## 三 启动前检查

确认 VMware 中的 Ubuntu 已启动，并且 VMware Tools 可用。不要同时运行旧 GPT-2 节点或另一轮 BERT 实验；它们可能占用 61320、61321、61330、61331 端口。

Ubuntu 新增的是虚拟机的数据盘，不是给物理电脑增加内存。数据盘挂载在 `/mnt/medshield-data`，容量 40GB。系统盘和数据盘是两个不同的文件系统。内存不足时加磁盘不等于提速；大量交换到磁盘反而会变慢。

在 Ubuntu 中查看实际资源：

```bash
df -h / /mnt/medshield-data
free -h
ps -eo pid,ppid,stat,comm --sort=-rss | head -15
```

不要直接用 `pkill python` 清理环境。不要删除账本、模型、构建产物或正在运行的作业目录。只有确认属于本项目当前测试的任务，才使用其取消接口。

## 四 在这台电脑启动患者服务

已有环境不需要重新下载模型，也不需要全量编译 BumbleBee。打开 PowerShell：

```powershell
Set-Location 'D:/mju/福建省大学生数据安全大赛'
$env:PYTHONUTF8='1'
$env:HCPG_ROOT=(Resolve-Path '04_源码与实验工程/hcpg_frozen').Path
$python=(Resolve-Path '06_临时与缓存/medshield-test-env/Scripts/python.exe').Path
$private=(Resolve-Path '06_临时与缓存/patient_demo_private_v1').Path
Set-Location '04_源码与实验工程/medshield_execution'
& $python -m patient_model.patient_demo --private-root $private
```

启动程序会在需要时询问 Ubuntu 用户名和密码，密码输入不显示，也不写入文件。不要把密码粘贴进申报书、日志或代码。若 8503 已有本服务运行，直接打开页面，不要再启动第二份。

在 Windows 浏览器打开 `http://127.0.0.1:8503/`。这里的地址指 Windows 本机，不是 Ubuntu 浏览器。原 GPT-2 界面的 `127.0.0.1:8000` 是另一套演示，不能混淆。

新机器安装 Python 端依赖时，在独立 Python 3.12 环境中执行：

```powershell
python -m pip install -r requirements.patient.txt
```

这条命令只安装宿主控制端，不能代替安装 Ubuntu 的原生 SPU。Ubuntu 本轮复用的版本是 Python 3.10、JAX 0.4.26、Flax 0.8.2、Transformers 4.31.0、NumPy 1.26.4；模型文件和原生库必须与清单一致。

## 五 页面怎么使用

1. 在本机私有 `access_PRIVATE.json` 中找到 `patient` 令牌，粘贴到左侧患者访问令牌栏。不要把整个文件发给别人。
2. 使用页面里的虚构示例，点击“开始私密分类”。保存返回的 `job-…` 编号。页面刷新后可以重新填入这个编号查询进度。
3. 等待完成。实际时间受虚拟机内存、交换空间、宿主负载影响；页面不是聊天机器人连续生成文本。
4. `COMPLETED` 后查看服务类别。`human_review` 表示转人工，不是第六个已经训练的分类标签。
5. 选择接收方，点击“同意分享类别”。授权有效期 10 分钟。
6. 右侧使用对应接收方的令牌，例如挂号服务使用 `registration`。填写授权编号并领取。错误接收方会被拒绝。
7. 点击“撤回授权”后再领取，应被拒绝。之前已经披露的账本记录仍然存在。

关闭网页不会自动取消计算。需要停止时使用“取消计算”。只有收到虚拟机确认且对应计算组停止后，状态才会成为 `CANCELLED`。如果断线或结果未知，应使用“核对中断任务”，不要重新提交相同请求赌一次。

## 六 任务状态与常见问题

| 状态或提示 | 含义及处理 |
| --- | --- |
| QUEUED | 已记录任务，等待可信执行器分派。 |
| RUNNING | 正在执行，继续查询同一个任务编号。 |
| EXECUTION_UNCERTAIN | 执行结果未知，不能当作失败重算，也不能分享。先核对原任务。 |
| COMPLETED | 计算成功；外部披露仍需单独授权。 |
| CANCELLED | 已确认取消，不含结果引用。 |
| FAILED | 计算或数值检查未通过，不允许明文回退。保留任务编号和日志；超过误差门槛也会失败。 |
| ENGINE_BUSY 或 RECONCILIATION_REQUIRED | 仍有任务占用，先查询、核对或确认取消。 |
| INPUT_TOO_LONG_OR_UNSUPPORTED | 超过 32 个 token 等输入边界，缩短虚构句子再试。 |
| CANCELLATION_UNCONFIRMED | 未收到可靠取消确认，系统保留占用；不能假装已经停掉。 |
| 浏览器 NetworkError | 页面没有拿到响应，不等于模型一定失败；检查服务是否仍运行，再用原任务编号查询。 |
| Address already in use | 相关端口被另一进程占用。查明拥有者，不要盲目杀所有 Python。 |

服务私有日志为 `server_stderr.log` 或对应重启日志。每个任务在 Ubuntu 私有目录有 `secure_job.json`、`secure.log` 和成功结果文件。公开证据只取脱敏摘要，不把访问文件和份额打包。

## 七 Agent 接口与边界

普通 Agent 不使用患者令牌，不访问 `POST /tasks` 的原文输入，不读取结果私有文件。患者端与可信执行端独立部署，是这个版本的边界。

内部编排契约在 `orchestration/adapter_contract.py` 和 `algorithms.py`：

- `OpaqueJob` 只包含 `task_id`、`plan_sha256`、`input_handle`、`trusted_gate_receipt`、`model_id`。
- 外层 `job_id` 是执行编号，不能拿 `task_id` 顶替。显式调用 `submit_bound(job_id, job)`。
- `DurableBumbleBeeAdapter` 提供 `capability`、`submit_bound`、`status`、`cancel`；提交前持久化不确定状态，重复提交不会重新计算。同编号不同绑定会拒绝。
- `VmwareBertTransport` 根据算法 ID 使用 Original 或 Lite；凭据由运行时回调提供。
- 只有 `COMPLETED` 的 `EngineReceipt` 含 `result_reference`；其他状态不能偷偷附带结果。
- `AuthorizedBinding` 由可信宿主核验主体、用途、快照、工作负载摘要和两方安全要求。LLM 不能自己签发授权或补造可信回执。

当前患者演示采用专门的本机合成演示能力描述；普通 Agent 的默认 registry 保持 `UNAVAILABLE`。原因是独立两方部署资格、完整模型范围、正式基准和风险语义验证仍不能由几条成功样本替代。接口已经有真实后端，并不代表现在可以把整个生产能力标成 READY。

患者 HTTP 接口只绑定本机 8503：

| 接口 | 身份与作用 |
| --- | --- |
| GET /health | 公开演示状态，不包含患者数据。 |
| POST /tasks | 患者；`text` 与 `synthetic: true`，真实密态计算。 |
| GET /tasks/{job_id} | 患者；查看自己的演示任务状态和结果。 |
| GET /control/tasks/{job_id} | 独立 agent 身份；只返回任务状态、模型和公开形状等元数据，不含原文、份额、类别或结果引用。 |
| POST /tasks/{job_id}/reconcile | 患者；核对原任务，不重新提交。 |
| POST /tasks/{job_id}/cancel | 患者；确认取消。 |
| POST /tasks/{job_id}/consent | 患者；`recipient` 和 `confirmed: true`。 |
| DELETE /consents/{reference} | 患者；撤回授权。 |
| POST /shares/{reference} | 被授权的接收方；取得最小类别结果。 |

所有有权限的接口使用 `Authorization: Bearer <运行时令牌>`。示例不提供真实令牌。当前是单个合成患者身份演示，多患者登录、会话和机构目录不是已经完成的功能。

## 八 轻量化到底改了哪里

GPT-2 历史补丁是“最后 token 的完整词表分块投影”。它不能直接搬到 BERT 分类头。本轮 BERT 的改动是 `patient_model/bert_cls_lite.py`：最后一层只计算分类所需的 CLS 查询位置，键和值仍保留整段输入，后续该层输出也只保留 CLS。模型权重、输入长度、安全参数不变。

这是一项有代码、有数值对照的结构优化尝试，不是密码学协议首创。它只适用于这里的推理分类任务；不能用于需要每个 token 输出、训练、跨注意力或解码器缓存的任务。补丁是单进程上下文管理器，退出后恢复原函数。

原 upstream4 配置的两组各六轮探索基准均没有证明稳定加速，因此默认使用 Original。最新含资源采样的一组中，Original 密态耗时中位 120.50 秒，Lite 148.56 秒；单条上游 Link 发送计数分别约 231.65 MiB 和 189.94 MiB。后者是取整的单条记录，不能说成精确两方总通信。单次更快、计算图更小都不能代替稳定性能证据；申报材料必须如实保留负结果。

数值修正与 Lite 是两件不同的事。上游指数函数原近似使用 4 轮参数，本轮单独采用 8 轮（`accurate_exp8`）；它改变近似计算的精细程度，没有改 CHEETAH、FM64、定点精度、模型权重或拒识阈值。新算法版本为 `rbt3-original-exp8-v1` / `rbt3-lite-exp8-v1`。旧任务保存 `upstream4`，新旧 Adapter 和结果目录分别保留；不清空账本，也不把旧结果改标为新实验。上述耗时数据属于旧配置，不能迁移成 exp8 的性能结论。

## 九 复现测试

在开发源码目录运行，临时目录和冻结核心路径先设好：

```powershell
$env:TEMP=(Resolve-Path '../../06_临时与缓存/tmp').Path
$env:TMP=$env:TEMP
$env:PYTHONUTF8='1'
$env:HCPG_ROOT=(Resolve-Path '../hcpg_frozen').Path
$env:HCPG_ORIGINAL_ROOT=(Resolve-Path '../hcpg_legacy_test').Path
$python=(Resolve-Path '../../06_临时与缓存/medshield-test-env/Scripts/python.exe').Path
& $python -m pytest -q
& $python -m pytest orchestration/tests -q
& $python -m patient_model.attack_experiment --output '../../output/attack_reproduction'
```

普通 `pytest` 只收集旧平台 `tests`，因此编排测试需要第二条命令，不能漏掉。本轮旧平台 560 项通过；编排与新增患者测试 124 项通过。冻结 P0 本体另有两项历史 exact 夹具缺失，不能把它们说成已经通过；缺失文件在交接包和本地历史压缩包中均未找到。

真实 HTTP 验证会启动真实计算，不要在已有基准或用户任务运行时执行：

```powershell
& $python -m patient_model.verify_patient_http `
  --private-root '../../06_临时与缓存/patient_demo_private_v1' `
  --output '../../output/http_reproduction.json'
```

浏览器复现脚本 `patient_model/verify_browser.cjs` 需要 Playwright、Chrome 和录屏组件。它回看已经完成的真实任务，并实时执行授权/拒绝/撤权；录像中有明确说明，不是伪装成一次新的实时推理。

## 十 回退与重新编译

回退本轮 BERT Lite：默认使用 Original，不进入 `cls_only_final_layer()`。停止当前任务后再修改和重新启动，不能在计算过程中替换代码。

GPT-2 历史补丁有 `.pre_medshield`、`.pre_projection`、`.pre_recovery` 备份。先比较具体文件，不要无差别覆盖整个目录。R7 checkpoint 脚本已改为从 `--repo`、`BB_REPO` 或用户主目录发现路径；不再依赖另一用户的 `/home/klkbyt/...`。

本轮 BERT 使用原生 SPU 构建产物和 Python 扩展，没有新编译一套虚假的“轻量框架”。现有节点和库位于 `~/OpenBumbleBee/bazel-bin`。只有原生库确实缺失时，才在 Ubuntu 原仓库按它原有环境编译对应目标，例如：

```bash
cd ~/OpenBumbleBee
bazel build //examples/python/utils:nodectl //examples/python/ml/flax_gpt2:flax_gpt2
```

这条是从现有 Bazel 目标恢复构建产物的命令，不是本轮重新全量编译成功的声明。重新构建前检查磁盘、依赖和当前任务。不要导入已经标成 STALE 的旧 OVA。

保留原账本、作业记录、模型清单和失败证据。回退程序不等于回退接收方已经知道的事实；不能通过删除账本重新获得分享额度。

## 十一 演示与申报口径

建议展示顺序：一句合成输入、真实计算完成、错误接收方拒绝、正确接收方最小结果、撤权后再拒绝、最后展示组合攻击的对照和 Lite 的完整实验。录像回看与现场实时计算必须区分。

可以讲团队完成的具体工作：固定任务与标签、训练线性分类头、CLS 计算裁剪、实际数值对照、输入句柄和两方份额绑定、持久作业恢复、接收方同意与记账、可复现攻击对照。不能讲“已证实普遍加速”“临床准确率 95%”“密码协议首创”“保证一等奖”。

项目仍需要独立人工数据复核、覆盖更多真实任务形态的评价、独立机器两方部署验证，以及生产 Agent 的完整能力资格与风险语义接入。工程演示通过不等于这些要求已经关闭。



