# T02 分类契约决策
本次明确五个可学习服务类别，human_review 是拒识出口，不作为第六种疾病/服务类别。
appointment：办理预约、挂号、改约；lab_report：查询/理解检验报告的服务请求；medication_consult：药物相关咨询服务；mental_health_support：心理支持服务；general_consult：其他明确的一般咨询。多重意图、无关输入、缺乏依据时转人工，不能随意归入 general_consult。
所有样本为合成文本；仅分类服务需求，不诊断疾病。按语义模板族划分训练/验证/保留集，近义改写不得跨集合。阈值仅在验证集选定；冻结保留集后不得调参。
已冻结 hfl/rbt3 编码器和训练后的线性分类头，完整摘要见 config/patient_classification/model_manifest.v1.json；阈值和输入边界见 contract.v1.json。新增40GB虚拟机数据盘存放模型与新实验，旧GPT-2材料继续保留为历史工程证据。
数据卡、预登记指标、训练代码和新措辞测试已落盘。独立人工复核仍缺失，新措辞 macro-F1 未过门槛，因此生产能力保持 UNAVAILABLE。冻结文件不等于模型已经达到生产质量。
