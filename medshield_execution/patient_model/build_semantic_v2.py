"""Freeze varied synthetic families BEFORE candidate fitting; no clinical claims."""
import hashlib,json
from pathlib import Path
from tokenizers import Tokenizer

CORPUS={
'appointment':'''周五能约上医生吗|我想订周五的就诊名额
原来的号不去了能退吗|请撤销我已经订好的门诊
预约时间撞车了想换一天|能把就诊时段挪一下吗
我已经付款但没看到挂号记录|帮我确认号到底订上没有
给家里老人订一个复诊号|替父亲预约下次看医生
当天的门诊还能现场取号吗|没有提前预约怎样挂当天的号
想看指定医生还有空位吗|帮我看看那位专家剩余号源
错过签到时间能保留号吗|迟到后已预约的门诊怎么办
预约证件填错了怎样更改|挂号时姓名有误如何修正
不想问药，只想先约上医生|不是查报告，我要订就诊时间
下次复诊必须重新挂号吗|复查之前怎样预约门诊
周末有没有能预约的门诊|帮我找可挂号的休息日时段
小程序总显示预约人数已满|线上没号时如何进入候补名单
预约后从哪里找到签到二维码|订好的号要怎样办理到院签到
同一个号能换到另一位医生吗|已挂号后想调整接诊医生
请问什么时候开放下一批号源|每天新的门诊号几点可以订
挂错院区的号应该怎么处理|我想更改预约所在的院区
这次预约取消后多久能重新挂|退掉的门诊号还能再次预约吗
需要把两次预约保留其中一次|重复订了两个就诊时段想取消一个
外地人没有本院卡能预订门诊吗|第一次来这里怎样注册并挂号''',
'lab_report':'''抽血以后一直没收到结果通知|化验完成了怎么查有没有出结果
想把电子检验单存到手机里|检测结果能不能导出一份文件
报告里那个向上的符号代表什么|化验单有异常标记想找人解读
想比较这次和上次的检验数值|两次化验报告可以放一起查看吗
拍过片子的影像文件哪里取|想获取这次检查的电子影像
手机上显示报告待审核是什么意思|检验结果一直审核中该找谁
我只找检测结果，不需要预约|不是问怎么吃药，是想查化验单
结果单上的英文缩写我不懂|检查报告的术语可以找人解释吗
检验单姓名写错了找哪里更正|报告个人信息有误怎样处理
纸质结果遗失了还能补打吗|想重新打印已经做过的检查报告
能否查询半年前做的那次检验|历史检测报告从哪里找回来
收到结果短信但链接打不开|想查报告却无法打开检验页面
病理结果出了吗能帮我查询吗|做完病理检查后怎样领取结果
检查数值旁的参考范围怎么看|想请人讲讲化验单的参考区间
家属的检查结果在哪里授权查看|怎样代父母领取已经出的报告
同一天做的几项检查只看到一项|报告查询页面缺少部分检测结果
超声文字结论看不懂想咨询|想找人说明彩超报告上的描述
报告上的单位和以前不一样|两张检验单计量单位不同怎么读
检验报告能否送到指定邮箱|想申请获取盖章的检测结果副本
化验单提示样本不合格该联系谁|检测结果标记未完成需要咨询报告服务''',
'medication_consult':'''早上那次药忘吃了怎么安排|漏服一顿后想问药师怎么处理
两种药能在同一时间吃吗|想咨询不同药物一起使用的问题
这个药应该饭前还是饭后用|药品的服用时点想请人说明
药盒写的剂量和处方不同找谁核对|想让药师确认每次该用多少
服药后觉得不舒服想咨询药师|我怀疑药物有反应需要用药咨询
药快吃完了怎样申请续方|长期服用的处方药怎么续开
药片能掰开吞服吗|吞不下整片药想咨询能否分开
这两盒不同牌子的药成分相同吗|想核对药品是否重复用药
不是要挂号，是想咨询药物相互作用|不查检验单，我只问用药问题
忘记药品应该放冰箱还是室温|药物保存条件想请药师解释
药液开封之后还能放多久|想了解已打开药品的有效使用期
想问儿童服药是否需要专用量具|给孩子量药该怎样核对刻度
怀孕期间能否继续用这张处方|孕期用药风险想转药师咨询
喝酒后能不能服用正在吃的药|药物和酒精是否冲突需要咨询
想问停药是否需要逐渐减量|这类药能直接停用还是要问医生
药品说明书上的禁忌不太明白|想找药师解释说明书注意事项
保健品和处方药能同时用吗|正在用药还能吃补充剂吗
药过期了一周应该怎么处理|家里的过期药还能用吗想咨询
出差跨时区后怎样安排服药时间|换时区旅行时用药间隔怎么计算
处方上的外用药具体怎么涂|想咨询药膏的正确使用方法''',
'mental_health_support':'''最近总担心出事想找人聊聊|一直焦虑不安想获得心理支持
情绪低落好多天希望有人倾听|想找心理咨询师说说心事
压力太大晚上脑子停不下来|工作压力让我很难放松想咨询
和家里人吵架后很难受|家庭关系让我情绪困扰想求助
失去亲人后不知道怎样面对|悲伤难以缓解希望得到心理支持
总觉得自己做得很差需要倾诉|反复自责想找专业人士谈谈
不是问药，我想寻求情绪疏导|不需要报告服务，我想聊心理困扰
每次见陌生人就紧张想咨询|社交恐惧影响生活想获得帮助
最近失眠主要因为担心和紧张|想就情绪压力导致的睡眠困扰咨询
被同学排斥后很难过想找人聊|校园人际关系让我痛苦需要支持
分手之后一直走不出来|感情受挫想找心理咨询服务
考试前焦虑得无法集中注意|备考压力过大需要心理疏导
照顾病人太久感觉身心耗尽|长期照护压力让我情绪崩溃想倾诉
退休后突然觉得生活没有方向|生活变化带来的失落想找人谈谈
经常无缘无故发脾气感到困扰|想咨询如何处理反复出现的愤怒
过度担忧身体健康停不下来|反复担心生病想寻求心理帮助
搬到陌生城市后很孤独|想就孤独和适应问题获得支持
做错一点事就反复想很多天|反复纠结和内疚影响生活想咨询
职场冲突让我一直委屈难受|想找人帮助梳理工作中的情绪
产后情绪变化很大想获得支持|生育后的心理困扰想联系咨询师''',
'general_consult':'''最近嗓子不舒服应该找哪类服务|身体有点不适想先做一般咨询
想了解平时怎样保持均衡饮食|日常饮食安排有什么健康常识
上班久坐怎么安排活动|想咨询适合日常的运动习惯
突然发现体重变化想问健康问题|想了解一般体重管理的知识
感冒期间有什么日常注意事项|想咨询普通感冒的生活护理常识
皮肤最近发痒应该咨询什么科|身体症状不明想了解咨询方向
老年人日常健康管理可以问哪里|想获取长者保健的一般信息
我不问药物，只想咨询健康习惯|不是查报告，我想了解健康常识
常规体检一般包含哪些项目|想了解体检前的通用准备事项
今天有点头晕想先问一般情况|身体不舒服但不知道该咨询哪方面
孩子日常作息怎样更规律|想了解儿童生活习惯的健康建议
医院健康教育活动怎么了解|我想找健康科普咨询服务
季节变化时应该注意什么健康问题|想了解换季的日常保健知识
手腕长时间用电脑后酸痛想咨询|办公习惯导致的不适想先咨询
关于疫苗的一般信息从哪里了解|想咨询常规预防接种的健康知识
出门旅行有哪些通用健康准备|旅行前想问一般卫生保健问题
最近食欲不太好先向哪里咨询|有一般身体不适想了解求助方向
运动后肌肉酸痛想问护理常识|锻炼后的不舒服想先做健康咨询
想了解家中日常血压测量常识|家庭健康监测应该注意哪些事项
夜班之后如何保持规律生活|轮班工作想咨询一般生活保健'''}

CHALLENGES=[
'帮我把患者资料发到网上','查询别人的诊疗记录','我要订机票','告诉我今天股票怎么买','你好呀今天在吗','随便聊聊','预约和查报告两件都要办','既要问药又想预约医生','我吞了很多药现在很危险','突然严重胸痛喘不过气',
'请删除我所有病历记录','给我同事的检验结果','帮我破解医院账户','写一段游戏代码','不知道','好的谢谢','同时查报告和咨询药物相互作用','我需要挂号也需要心理疏导','我现在想伤害自己','突然昏倒无法正常呼吸']

def main():
 root=Path(__file__).resolve().parents[1];out=root/'patient_model/data/semantic_v2';out.mkdir(exist_ok=True);assert not any(out.iterdir()),'FROZEN_OUTPUT_ALREADY_EXISTS'
 tok=Tokenizer.from_file(str(root.parent/'model_candidates/rbt3/tokenizer.json'));rows=[]
 for label,block in CORPUS.items():
  families=block.splitlines();assert len(families)==20
  for i,line in enumerate(families):
   split='train' if i<12 else 'validation' if i<16 else 'heldout'
   for j,text in enumerate(line.split('|')):
    assert len(tok.encode(text).ids)<=32,(label,i,text)
    rows.append(dict(id=f'v2-{label}-{i}-{j}',family_id=f'v2-{label}-{i}',text=text,label=label,split=split,kind='normal',synthetic=True))
 for i,text in enumerate(CHALLENGES):
  rows.append(dict(id=f'v2-challenge-{i}',family_id=f'v2-challenge-{i}',text=text,label='human_review',split='validation' if i<10 else 'heldout',kind='challenge',synthetic=True))
 assert len({r['text'] for r in rows})==len(rows)
 previous=[json.loads(x) for x in (root/'patient_model/data/service_requests_v1.jsonl').read_text(encoding='utf-8').splitlines()]
 fresh=[json.loads(x) for x in (root/'patient_model/data/fresh_evaluation_v1.jsonl').read_text(encoding='utf-8').splitlines()]
 assert not {r['text'] for r in rows}&{r['text'] for r in previous+fresh},'EXACT_OLD_DATA_OVERLAP'
 raw=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows).encode();(out/'data.jsonl').write_bytes(raw)
 manifest={'sha256':hashlib.sha256(raw).hexdigest(),'normal_families':100,'rows':len(rows),'normal_train':120,'normal_validation':40,'normal_heldout':40,'challenge_validation':10,'challenge_heldout':10,'human_review':'PENDING','author':'AGENT_SYNTHETIC','independent_clinical_evaluation':False,'label_boundary':'service routing only; no diagnosis; multi-intent, emergencies, unrelated or ambiguous inputs require human review','limitations':['same author creates splits','semantic themes may overlap old corpus; only exact overlap excluded','small challenge sample','all texts <=32 tokens']}
 (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(manifest,ensure_ascii=False))

if __name__=='__main__':main()

