# 可信宿主兼容性扩展 v1
新增可选 Adapter 方法 submit_bound(job_id: str, job: OpaqueJob)。它只接收作业ID和原有不透明任务，不向计算器发送认证主体等私有绑定字段。
原submit(OpaqueJob)仍保留；只在job_id等于task_id的旧路径使用。不相等时，没有submit_bound的适配器在分派前报EXPLICIT_JOB_BINDING_REQUIRED，不擅自改写task_id。
status(job_id)用于核对已持久化的不确定/运行中作业；返回的job_id、算法、版本与状态必须匹配。查询前及接受回执前重新核验授权。核对失败保留旧状态，禁止自动重算。完成回执不授权释放。
本轮已实现 DurableBumbleBeeAdapter 和 VmwareBertTransport，真实双适配器验收结果单独存于 T07_real_durable_pair.json（仅在该报告实际存在且两条完成时才算该项通过）。生产适配器资格与本机合成演示分开，默认 registry 不改变。并发撤权和释放仍由最终 Release Gate 重新检查。
