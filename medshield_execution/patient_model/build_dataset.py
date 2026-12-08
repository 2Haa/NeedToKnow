"""Small synthetic prototype corpus. Not a clinical dataset or independent validation."""
import json,hashlib
from pathlib import Path
SEEDS={
'appointment':['我要预约明天的门诊','请帮我挂一个内科号','想把周一的预约改到周三','怎样取消已预约的门诊','我想查询预约是否成功','帮我预约复诊时间','需要预约专家门诊','我想了解挂号流程','想预约周末就诊时段','门诊号源满了如何候补','我需要调整就诊日期','请查询下周可预约的号源'],
'lab_report':['我想查询验血报告','请解释检验单上的箭头','化验结果在哪里下载','检查报告什么时候出来','需要查看上次的血常规结果','请帮我找尿检报告','我想了解检验结果的参考区间','报告上的单位是什么意思','化验单有一个数值标红','能帮我查看体检报告吗','我需要打印检查结果','如何获取昨天的检验单'],
'medication_consult':['这个药应该饭前还是饭后吃','忘记吃药了该咨询谁','想问药物之间能否一起使用','需要药师解释药品说明书','我想咨询药物的保存条件','请帮我了解药品的服用时间','吃药后不舒服想咨询药师','我需要了解药物的禁忌','我想咨询用药注意事项','药片能不能掰开服用','药物过期后应该怎么处理','请安排药师解答用药疑问'],
'mental_health_support':['我想找心理咨询师聊聊','最近情绪低落需要心理支持','我需要有人帮助缓解焦虑','压力很大想寻求心理帮助','希望获得情绪疏导服务','我想了解心理咨询的方式','总是感到孤独想得到心理支持','希望和心理专业人员谈心','我需要心理方面的支持','最近心情不好想找人倾诉','我想参加情绪管理咨询','请帮我联系心理辅导服务'],
'general_consult':['我想咨询一般健康知识','请介绍日常健康管理服务','想了解合理作息的健康知识','需要一般的健康咨询','我想了解体检有哪些项目','请介绍医院的健康教育服务','想学习日常保健知识','我需要咨询健康生活方式','请提供健康科普咨询入口','我想了解运动与健康的知识','需要了解均衡饮食的常识','请介绍一般健康咨询服务']}

def build():
 rows=[]
 for label,seeds in SEEDS.items():
  for i,text in enumerate(seeds):
   split='train' if i<8 else 'validation' if i<10 else 'heldout'
   for j,prefix in enumerate(['','你好，','请问，','麻烦帮忙，']):
    rows.append(dict(id=f'{label}-{i:02d}-{j}',text=prefix+text,label=label,family_id=f'{label}-{i:02d}',split=split,synthetic=True,authoring_version='agent-authored-v1'))
 assert len({r['text'] for r in rows})==len(rows)
 return rows
if __name__=='__main__':
 out=Path(__file__).resolve().parent/'data';out.mkdir(exist_ok=True)
 data=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in build()).encode()
 (out/'service_requests_v1.jsonl').write_bytes(data)
 (out/'manifest.json').write_text(json.dumps({'sha256':hashlib.sha256(data).hexdigest(),'count':240,'families':60,'human_review':'PENDING','challenge_set':'NOT_YET_CREATED','limitations':['Prefix variants are correlated, not independent samples','Agent-authored labels require independent human review','No clinical validation']},indent=2))
 print('Wrote 240 synthetic rows, 60 disjoint families; human review pending')
