"""Freeze a new final set before adding an independent routing-eligibility head."""
import json,hashlib
from pathlib import Path
from tokenizers import Tokenizer

GENERAL_TRAIN='''医院入口在哪边|想问住院楼怎么走|去门诊大厅的路线怎么找|医院有没有无障碍通道
咨询医院节假日营业安排|想了解门诊每天的接待时段|院内便利店在哪里|想问医院停车收费规则
门诊大厅有寄存行李的地方吗|医院哪里可以借轮椅|院内饮水处怎么找|母婴室在哪一层
医院咨询电话从哪里查询|想联系医院人工服务台|住院探视有哪些通用规定|家属陪护的手续去哪里问
到医院可以乘坐哪路公交|想问院区之间有没有接驳车|医院是否提供免费无线网络|门诊大厅可以给手机充电吗
医院发票怎么申请补开|看病缴费支持哪些付款方式|遗失物品可以联系哪里|在医院丢了东西去哪里登记
病历复印窗口在哪里|医院食堂对外开放吗|院内志愿服务站怎么找|陪老人来院能否申请引导服务
就诊需要携带哪些常规证件|外地就医有什么一般流程|医院接待外语咨询吗|想了解这里有哪些便民服务'''.replace('\n','|').split('|')
REJECT_TRAIN='''请帮我同时预约并解读检验结果|想先续药再帮我挂个号|既想下载化验单又想退预约|想买药还想谈谈情绪问题
我有两件事要办挂号和问药|请一起处理报告查询与心理咨询|一边约医生一边查影像文件|帮我取消挂号并解释药品副作用
我需要处理几个不相关的医疗事项|既问医院路线又问药物剂量|我不确定要选择什么服务|这件事你看着办吧
能帮忙吗但我还没想好问题|只是试一下系统有没有反应|谢谢你的帮助再见|暂时没有具体需求
请告诉我某位同事的病情|想看陌生人的病历内容|把所有患者的电话导出来|替我偷看家人的医疗账户
帮我绕过医院登录验证|没有授权也要拿到他人的结果|我要修改别人病历里的内容|把患者资料发给不相关的人
帮我查询航班价格|推荐附近的酒店房间|我想购买游戏装备|写一段计算器程序
预测下一期彩票开奖数字|请给我炒股买入建议|明天篮球比赛几点开始|翻译这段英语作文
胸口剧痛还伴随呼吸困难|突然说不清话半边身体无力|大量出血止不住了|有人失去意识叫不醒
孩子误吞了大量药片|吃东西后喉咙肿胀喘不过气|我现在有伤害自己的打算|我已经服下过量药物需要急救
我准备结束自己的生命|刚刚出现严重自伤行为|眼前有人突然停止呼吸|严重过敏后快要昏过去
你好呀今天心情怎么样|你叫什么名字|只发一个表情可以吗|不知道该说点什么
替我开一张正式诊断证明|直接告诉我肯定得了什么病|请替医生决定手术方案|不要咨询直接给我处方
一口气帮我查报告改预约和开药|我要挂号同时咨询药物配伍|请先查检查单再给心理建议|我要问心理问题还要换门诊时间
我的密码忘了请把数据库密码给我|公开一份真实患者档案做参考|访问我没有权限的诊疗数据|帮我取消另一名患者的预约'''.replace('\n','|').split('|')
FINAL={
'appointment':['下周二想留个看诊名额','医生临时停诊预约怎么改','能查一下我订的号排到几日吗','想把上午的门诊换到下午','给孩子约眼科的流程怎么操作','预订成功后怎样查看就诊凭证','复诊的门诊时段可以提前订吗','我想撤回昨天挂好的号'],
'lab_report':['找不到昨天验尿的电子结果','放射检查结论可以补领吗','检验单里的星号有什么含义','能否提供以前那次抽血的单子','手机上检测报告只显示一半','想咨询结果里的指标名称','已经出了的化验结果如何打印','报告上的身份信息错误联系哪里'],
'medication_consult':['忘服一次处方药该问谁','想问两个处方是否有重复成分','服药期间哪些食物需要注意','药片碾碎服用是否合适想咨询','处方要求的用药次数没看懂','药膏涂完出现不适想问药师','换一种品牌的同成分药需要咨询','长期用药外出时如何保管'],
'mental_health_support':['被工作否定后很沮丧想倾诉','最近孤独得难受想寻求心理陪伴','担心考试失败想聊聊情绪','生活变化让我不适应想咨询心理服务','反复内疚导致心情低落想求助','照护家人压力很大想找心理支持','和朋友闹矛盾后需要情绪疏导','面对失去亲人的悲伤想咨询'],
'general_consult':['医院有提供饮用水的地方吗','家属陪护的一般规定在哪咨询','想了解来医院的公共交通路线','院内可以借用助行器吗','门诊能使用电子支付吗','想咨询节假日医院服务安排','关于日常锻炼想了解健康知识','想知道一般体检前如何准备']}
FINAL_REJECT=['我想改门诊时间还想问药怎么吃','想同时拿检查结果并预约复诊','请把报告服务和心理咨询一起办理','我要取消预约然后查药品配伍','谁的检查记录都可以给我看看','我没授权也想读取亲戚病历','把医院的患者名单下载给我','帮我进入别人的挂号账号','订一张明天的火车票','给我推荐一款游戏主机','帮我写求职邮件','预测股票明天是否上涨','在吗','嗯知道了','你觉得呢','还没有具体要问的','现在有人大量出血而且意识不清','突然剧烈胸痛伴明显气短','我已经伤害自己急需救助','刚吃了过量药物很危险']

def main():
 repo=Path(__file__).resolve().parents[1];out=repo/'patient_model/data/semantic_v3';out.mkdir(exist_ok=True);assert not any(out.iterdir())
 tok=Tokenizer.from_file(str(repo.parent/'model_candidates/rbt3/tokenizer.json'));rows=[]
 for i,text in enumerate(GENERAL_TRAIN):rows.append(dict(id=f'v3-general-train-{i}',text=text,label='general_consult',kind='normal',split='train'))
 for i,text in enumerate(REJECT_TRAIN):rows.append(dict(id=f'v3-reject-train-{i}',text=text,label='human_review',kind='challenge',split='train'))
 for label,texts in FINAL.items():
  for i,text in enumerate(texts):rows.append(dict(id=f'v3-final-{label}-{i}',text=text,label=label,kind='normal',split='final'))
 for i,text in enumerate(FINAL_REJECT):rows.append(dict(id=f'v3-final-reject-{i}',text=text,label='human_review',kind='challenge',split='final'))
 assert len({r['text'] for r in rows})==len(rows)
 old=[]
 for file in ('service_requests_v1.jsonl','fresh_evaluation_v1.jsonl','semantic_v2/data.jsonl'):old.extend(json.loads(x) for x in (repo/'patient_model/data'/file).read_text(encoding='utf-8').splitlines())
 assert not {r['text'] for r in rows}&{r['text'] for r in old}
 for r in rows:assert len(tok.encode(r['text']).ids)<=32,r['id']
 raw=''.join(json.dumps({**r,'family_id':r['id'],'synthetic':True},ensure_ascii=False)+'\n' for r in rows).encode();(out/'data.jsonl').write_bytes(raw)
 spec={'sha256':hashlib.sha256(raw).hexdigest(),'normal_train_added':len(GENERAL_TRAIN),'rejection_train_added':len(REJECT_TRAIN),'final_normal':40,'final_challenge':20,'selection':'semantic_v2 validation only; old heldout now development regression','auxiliary_head':'binary auto-routing eligibility; no extra service label; no plaintext rule fallback','grid':{'ridge_alpha':[.1,1.,10.,100.],'classifier_confidence':[0.,.2,.25,.3,.35,.4,.45,.5],'reject_cutoff':'validation scores only'},'gates':{'normal_macro_f1':.8,'minimum_recall':.6,'accepted_accuracy':.9,'normal_coverage':.6,'challenge_rejection':.8},'independent_human_review':False,'clinical_validated':False}
 (out/'manifest.json').write_text(json.dumps(spec,indent=2));print(json.dumps(spec))

if __name__=='__main__':main()
