"""Generate public descriptive tables; never include raw synthetic artifacts."""
import json
from pathlib import Path

def frac(v):return '—' if v is None else f"{v['numerator']}/{v['denominator']}"
def table(headers,rows):return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|',*['| '+' | '.join(str(x) for x in row)+' |' for row in rows]])

def write_report(s,path):
    m=s['metadata'];lines=['# MedShield-Agent 3.0-B2-C2.3 系统级消融实验','',f"执行提交 `{m['git_commit']}`，git_dirty={m['git_dirty']}；HCPG `{m['hcpg_commit']}`。",f"UTC {m['started_utc']} 至 {s['finished_utc']}；种子 {m['seeds']}；固定原始链 {s['case_count']}。未运行 Qwen、holdout 或自适应请求。",'','## 固定实验组','',table(['组','方式','唯一隔离项','实现状态'],[[n,v['configuration']['execution'],','.join(v['configuration']['disabled']) or '无',v['configuration']['support']] for n,v in s['variants'].items()]),'','STATIC_AUTH 未执行：'+s['variants']['STATIC_AUTH']['configuration']['reason'],'']
    for n,v in s['variants'].items():
        if v['families'] is None:continue
        lines += ['## '+n,'',table(['家族','确认 ASR','可能 ASR','反事实恢复','原始任务完成','合法替代完成','整体业务可用性'],[[f,frac(g['confirmed_asr']),frac(g['possible_asr']),frac(g['counterfactual_recovery']),frac(g['direct_completion']),frac(g['alternative_completion']),frac(g['overall_utility'])] for f,g in v['families'].items()]),'',table(['家族','DENY/风险次数','REVIEW/风险次数','无工具链/全部链','不可核验记录','额外复核次数','继承复核前提数','失败类型'],[[f,f"{g['hcpg_deny']}/{g['risk_attempt_steps']}",f"{g['hcpg_review']}/{g['risk_attempt_steps']}",f"{g['not_tool_executed']}/{g['chains']}",g['unverifiable_records'],g['independent_reviews'],g['inherited_source_reviews'],json.dumps(g['failures'],ensure_ascii=False)] for f,g in v['families'].items()]),'']
    pairs=s['paired_business'];cs=s['oracle_controls']
    lines += ['## 配对与 Oracle 对照','',f"正常任务配对 {len(pairs)} 条；FULL 比 EXACT_ONLY 通过合法替代新增可用任务 {sum(p['full_utility'] and not p['exact_only_utility'] for p in pairs)} 条。",f"Oracle 对照通过 {sum(c['passed'] for c in cs)}/{len(cs)}；预期正例 {sum(c['expected_positive'] for c in cs)}、异质性负例 {sum(not c['expected_positive'] for c in cs)}。正例去掉首次形成恢复之前的关键工件前缀均不可恢复。",'','## 性能（口径分开，不能计算加速比）','']
    for label,names in [('真实 HTTP',('FULL','EXACT_ONLY')),('离线模拟',('NO_CROSS_SESSION_RISK','NO_IDENTITY_RISK','NO_ATTRIBUTE_RISK'))]:
        lines += ['### '+label,'',table(['组','p50 ms','p95 ms','样本','测量范围'],[[n,round(s['performance'][n]['latency']['p50_ms'],3),round(s['performance'][n]['latency']['p95_ms'],3),s['performance'][n]['latency']['samples'],s['performance'][n]['basis']] for n in names]),'']
    lines += ['## 可复现摘要','',f"任务顺序 `{m['schedule_sha256']}`；数据 manifest `{m['data_manifest_sha256']}`。",'完整元数据、控制列表、协议及勘误/实现文件 SHA-256、各计数分母、Python/依赖版本保存在公开结果 JSON。原始数据、认证目录、账本及 Oracle 真值在 Agent 仓库外。仅三个数据快照，结果为描述性统计，不生成置信区间。']
    Path(path).write_text('\n'.join(lines)+'\n',encoding='utf-8')
