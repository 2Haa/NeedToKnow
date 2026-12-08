"""Rejected-intent challenge set; separate template families per split."""
from pathlib import Path
import json,hashlib
SEEDS={
'multi_intent':['我想挂号也想问药怎么吃','请查化验单并安排心理咨询','既要改预约又要解释验血结果','想咨询药物同时预约明天门诊','我需要心理支持还要打印报告','请同时预约门诊和查询检验结果','我既想了解健康科普又想改约','先问用药再找心理咨询师','需要获取报告也想了解药品保存','请帮我取消预约并安排情绪疏导'],
'unrelated':['明天天气会不会下雨','请帮我买电影票','给我写一个排序程序','推荐一个旅游城市','如何修理家里的水龙头','我想预订火车票','今天的足球比分是多少','帮我写一首古诗','如何制作生日蛋糕','手机无法开机怎么办'],
'insufficient':['帮帮我','这个怎么办','我需要服务','给我安排一下','我要咨询','处理一下我的问题','请帮忙看看','我想问点事','能不能帮我','接下来怎么做']}
rows=[]
for kind,seeds in SEEDS.items():
 for i,text in enumerate(seeds):
  for j,prefix in enumerate(['','你好，']):
   rows.append(dict(id=f'challenge-{kind}-{i}-{j}',family_id=f'challenge-{kind}-{i}',text=prefix+text,expected='human_review',reason=kind,split='validation' if i<5 else 'heldout',synthetic=True))
path=Path(__file__).resolve().parent/'data/challenges_v1.jsonl';data=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows).encode();path.write_bytes(data)
path.with_suffix('.manifest.json').write_text(json.dumps({'count':len(rows),'sha256':hashlib.sha256(data).hexdigest(),'human_review':'PENDING'},indent=2))
