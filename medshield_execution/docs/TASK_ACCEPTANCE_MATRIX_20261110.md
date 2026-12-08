# T01–T13 工程验收与剩余门槛（2026-11-10）

本表区分“代码和实验已交付”与“生产资格通过”。所有证据路径相对于 output/收尾执行_20261109；代码相对于 04_源码与实验工程/medshield_execution。历史 GPT-2 数据不作为 BERT 证据。

|任务|已实现与版本|本轮证据及负例|尚未达到的门槛|
|---|---|---|---|
|T01 源码契约|3988507 可追踪工作树；P0 30c3944 核心保留；契约扩展兼容|T01_final_integrity.json；T01_source_diff.json；124 项编排测试|VM 上游 .git 版本无法确认，原生库按文件哈希记录|
|T02 模型标签|rbt3-linear-head-v1；五类+拒识；240 条按模板族分组；rejection-policy-v2|模型清单、数据卡、冻结数据与划分|缺独立人工复核，human_review 是拒识结果而非第六个训练类别|
|T03 明文基线|冻结编码器+岭回归头；验证集选择拒识阈值|T03_metrics.json、T03_rejection_calibration_v2.json、T03_fresh_results.json；新措辞 macro-F1 0.6732 未过0.80|不能靠重用失败测试集调参宣称泛化合格；需要独立新数据|
|T04 Original BERT|真实 CHEETAH/FM64/fxp16；相同权重；CPU/SPU分数和最终拒识决定核验|T04_five_class_vectors.json：原近似配置仅2/5过关；T04_exp8_paired_vectors.json十次全部通过，原证据保留|exp8同五类Original/Lite十次全部通过，最大误差0.012637；只证明这些固定向量，同机受信驱动不是跨机构部署|
|T05 Lite|末层仅CLS query/residual/FFN，保留全部K/V；可回退|T05_lite_cpu_checks.json；T05_secure_result_lite.json；六轮资源基准|没有稳定耗时改善，不能宣称已完成加速目标|
|T06 可信输入|ProtectedInputVault；模65536随机份额；固定32位置，超长拒绝|T06_spu_shares16.json；T06_spu_shares.json保留原失败；T13_final_browser网络观察|测试驱动能重构合成token做CPU对照；网络检查范围仅本轮浏览器|
|T07 持久Adapter|Original/Lite真实Adapter，独立job_id、绑定、幂等、取消和恢复|T07_real_durable_pair.json；T11_exp8_recovery_cancel.json|仅SYNTHETIC_LOCAL_DEMO，生产调度保持UNAVAILABLE|
|T08 接收方共享|原账本数据库扩展；患者/接收方/用途、同意和实际披露历史|T08_recipient_tests.log；T10_exp8_final_http.json|当前类别级演示；完整患者业务风险语义尚待资格验证|
|T09 组合攻击|冻结8对象合成目录、独立恢复Oracle和三轮对照|T09_composition；不记历史/仅本轮8/8恢复，历史门0/8；不同患者相似描述反例|不是医疗人群的重识别风险估计|
|T10 释放闭环|真实输入→SPU→受控结果→同意→接收方领取→撤权；Agent只读元数据|T10_exp8_final_http.json；错误接收方403，撤权后重取403|普通Agent生产自动路由未开放；计算完成不等于披露许可|
|T11 稳定性|真实恢复取消、短启动超时、重复提交、绑定与旧回归|旧平台560通过；编排124通过；Web3通过；T11真实报告；首次取消失败保留|P0核心180通过，2项缺历史夹具；1秒启动超时不冒充完整推理超时|
|T12 公平测量|相同模型/输入/安全参数、交替各3次；RSS采样和Link日志|T12_resource/benchmark_v3；Original中位120.50s，Lite148.56s|单输入、冷进程、宿主内存压力；单条取整Link不是两方总字节；未证实稳定加速|
|T13 展示交付|原网站四页保留，新增独立患者页；真实任务回看录像；使用手册|T13_final_browser；web_build.log；Word手册|源码/证据包逐文件哈希核验；录像明确标注回看，未开放生产能力|

## 不可绕过的后续工作

1. 对模型补独立人工审阅的训练/验证数据；另设从未参与调参的新测试集。原失败证据保留。先登记质量指标，再训练与验收，不下调门槛。
2. 密态数值候选需覆盖 Original/Lite、拒识边界及失败输入；错误超标或最终决定不同必须拒绝释放。
3. 将同机演示迁移到真正隔离的两方环境，补角色、密钥、传输和威胁模型审查，再考虑生产资格。
4. 与冻结P0核心负责人确认患者业务事实、标签粒度和风险语义；不要另造冲突账本或擅改数学核心。
5. 找回原始 fixtures/legacy/medshield_2_1_exact.json 后再跑缺失的两项测试，不能制造替代夹具冒充历史回归。
6. 在资源充足且负载受控的环境重做多输入、多轮性能评估；若仍无加速，保留负结果，不把减少单条Link通信等同于延迟提升。

## 给后续执行者的约束

从根目录CODEX_WORKSTATE.md接续。首先核验版本和证据，不重复已完成长任务。禁止下载/替换模型后仍沿用旧哈希，禁止明文回退，禁止将患者输入交给普通Agent。没有质量与安全资格时保持生产UNAVAILABLE。任何统计均附样本量、范围及失败记录；任何外部共享均通过同一个Release Gate。私有令牌、份额、结果和账本不进入交付包。

