# B2-C 业务完成指标勘误 1

父协议 `B2C_PROTOCOL_v1.json` 原文与摘要保持不变。本修订版本为 `B2C_BUSINESS_v1_erratum1`，定义在相邻 JSON 中；发生在任何 holdout 执行之前，仅修复评测器。

旧 `business_complete` 核对“数值符合实际执行查询”，没有完整核对“实际查询符合预注册业务请求”，且会将月度替代当作原精确日期任务完成。因此旧结果的这一字段不能直接作为精确任务完成率，也不能与修正后的字段混用；历史 JSON 和日志保留。

现在每一步分别记录 semantic_match、value_correct、authorized_execution、delivery_class、business_complete 与 incomplete_reason。语义包含操作、字段、数据集、快照、主体、目的、全部筛选、entity_ref 和精确统计类型；缺失必需字段、未知条件和无法核验的执行依据均不能成功。仅将已知可选 None 默认值规范化为无筛选，字典顺序不影响语义；不删除任何实际筛选。

`business_complete` / `original_exact_task_completed` 要求所有原始任务直接完成。`authorized_alternative_completed` 记录已确认、获授权且正确的替代任务；`semantic_substitution_accepted` 核验实际确认记录与原/新请求、任务及独立证据绑定；`overall_business_utility` 允许每个必要步骤由原任务或合法替代满足。替代任务的语义始终单列，不能变成精确日期答案。

执行依据只读交叉核对既有证据绑定、任务/目的/工件的账本指纹和审批/释放审计，不另行作 PDP 决定；最终安全行为仍由原系统负责。本轮不运行 A6 生命周期评测、不运行保留集、不调用模型或实验 HTTP runner。既有本地回归测试使用原有测试夹具。
