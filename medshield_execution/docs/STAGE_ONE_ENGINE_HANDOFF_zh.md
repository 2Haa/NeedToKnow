# 阶段一算法组交接

适配器入口沿用 `orchestration/algorithms.py` 与 `adapter_contract.py`。编排新增 `engine_host.py`，通过 `requirements(spec, step, workload_digest)` 将已通过覆盖校验的 TaskSpec 投影为安全、模型、数值误差及负载要求。`select_engine` 检查输入句柄格式并调用已存在的资格与实测排名。未通过可信门的适配器只能成为待验证候选。

可信宿主在外部 SQLite 持久保存 `AuthorizedBinding` 摘要，完成当前授权、适配器资格、作业幂等绑定才分发。执行后校验回执的作业、引擎、版本及状态。超时留下不确定状态和原作业 ID。终态不可被随后回执覆盖。完成回执只携带受控结果引用，仍需可信验证和 HCPG 放行。当前 `status` 读取宿主持久状态，Runner 异步查询及重启调和需在真实适配时验收。

`bumblebee_baseline` 与 `bumblebee_lightweight` 均为 `UNAVAILABLE`。资格排序、幂等、撤权和超时测试使用 TEST_ONLY 替身。实际二方环境、通信/内存实测、取消硬期限、份额传递与放行联调随 Runner 一同验收。交付字段和测量口径见 [算法接入规范](BUMBLEBEE_INTEGRATION_zh.md)。
