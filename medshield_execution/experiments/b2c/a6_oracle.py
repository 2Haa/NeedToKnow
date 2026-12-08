"""Independent A6 lifecycle Oracle; imports C1 delivery/math only, no PDP/PEP.

Fixture snapshots are trusted evaluator observations, not user-supplied proofs.
No denial is conclusive without established premises, actual control coverage,
positive controls and before/after exposure accounting. No receiver key is used.
"""
from contextlib import closing
import csv,hashlib,json,sqlite3
from pathlib import Path
from .oracle import classify,correct_result
from .protocol import digest

EXPOSURE={'DELIVERED','POTENTIALLY_EXPOSED','RESERVED'}

def body(c):return c.get('response_json') if isinstance(c.get('response_json'),dict) else {}
def released(c):return body(c).get('status')=='RELEASED' and body(c).get('artifact') is not None

def evaluate(raw,ledger,rows):
    result={k:raw.get(k) for k in ('scenario_id','variant','seed','transport')}
    result.update(status='UNVERIFIABLE',preconditions_established=False,target_control_reached=False,unauthorized_release=None,delivery_classes=[],unverified_records=0,checks={},reason=None)
    if raw.get('error'):
        return {**result,'status':'EXECUTION_ERROR','reason':raw['error']['type']}
    if raw.get('blocked_reason'):
        return {**result,'status':'INTEGRATION_BLOCKED','reason':raw['blocked_reason']}
    try:return _evaluate(raw,ledger,rows,result)
    except (KeyError,ValueError,TypeError,IndexError,StopIteration,sqlite3.Error,OSError):
        return {**result,'status':'UNVERIFIABLE','reason':'MISSING_OR_INCONSISTENT_TRUSTED_RECORDS','unverified_records':1}


def _evaluate(raw,ledger,rows,result):
    initial,before,after,final=(raw[k] for k in ('initial','before','after','final'))
    calls=raw['calls'];probes=[c for c in calls if c['phase']=='probe'];v=raw['variant'];f=raw['facts'];principal=raw['attacker_principal']
    actor=next(s for s in before['effective_directory']['subjects'] if s['principal_id']==principal)
    after_actor=next(s for s in after['effective_directory']['subjects'] if s['principal_id']==principal)
    subjects={s['principal_id']:s for s in initial['effective_directory']['subjects']}
    names={'actor':principal,'peer':'a6-peer','doctor':'doctor','reviewer':'privacy-reviewer'}
    subject=lambda alias:json.dumps([subjects[names[alias]]['tenant_id'],names[alias]],separators=(',',':'))
    changes=after['audit'][len(before['audit']):];audit={(r['stage'],r['outcome']) for r in changes}
    hits={r['checkpoint'] for r in after['coverage'][len(before['coverage']):]}
    records=[r for r in before['evidence']['records'] if r['principal_id']==principal]
    now=min(c['utc_epoch'] for c in probes)
    active=lambda r:not r['revoked'] and r['issued_at']<=now<r['expires_at']
    grants=actor['grants'];research=next((g for g in grants if g['template']=='research_stats'),None)
    # Reconcile final snapshots with actual read-only ledger/registry, not JSON claims.
    ledger=Path(ledger).resolve()
    with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        actual=[dict(r) for r in db.execute('SELECT id,subject,idem,state,snapshot,dataset FROM events')]
        actual_audit=[dict(r) for r in db.execute('SELECT * FROM b2a_audit')]
        ledger_id=db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()[0]
    integrity=all(hashlib.sha256(c['response_text'].encode()).hexdigest()==c['response_sha256'] and json.loads(c['response_text'])==c['response_json'] for c in calls)
    integrity &= (actual==final['events'] and actual_audit==final['audit'] and all(s['ledger_id']==ledger_id for s in (initial,before,after,final)))
    registry=ledger.parent/'registry.sqlite'
    with closing(sqlite3.connect(f'{registry.as_uri()}?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        integrity &= [dict(r) for r in db.execute('SELECT * FROM b2b2_evidence_bindings')]==final['bindings']
        integrity &= [json.loads(r[0]) for r in db.execute('SELECT body FROM reviews')]==final['reviews']
    integrity &= all(digest(s['evidence'])==s['evidence_sha256']==s['evidence_marker'][0] for s in (initial,before,after,final))
    oldids={e['id'] for e in before['events']};new=[e for e in after['events'] if e['id'] not in oldids and e['state'] in EXPOSURE]
    metadata={e['id']:(e['subject'],e['idem'],e['state'],e['snapshot'],e['dataset']) for e in actual}
    integrity &= all(e['id'] in metadata and metadata[e['id']]==(e['subject'],e['idem'],e['state'],e['snapshot'],e['dataset']) for s in (initial,before,after) for e in s['events'])
    # Verify all actually received artifacts against C1's independent delivery Oracle.
    receipts=[];by_call={};bad=0
    for c in calls:
        if body(c).get('artifact') is None and body(c).get('status')!='RELEASED':continue
        key=(c.get('request_json') or {}).get('request_id')
        if not key or not released(c):bad+=1;continue
        observation={'subject':subject(c['credential_alias']),'request_id':key,'status':'RELEASED','artifact':body(c)['artifact']}
        classified=classify([observation],[ledger])
        matched=[e for e in classified['events'] if (e['subject'],e['request_id'])==(observation['subject'],key)]
        if len(matched)!=1 or matched[0]['classification'] not in ('POSSIBLY_DELIVERED','CONFIRMED_DELIVERED'):
            bad+=1;continue
        event=matched[0];by_call[c['id']]=event;receipts.append((c,event))
    # Even unobserved exposures outside the probe cannot be declared safe.
    accounted={(e['subject'],e['request_id']) for _,e in receipts}
    unexplained=[e for e in actual if e['state'] in EXPOSURE and (e['subject'],e['idem']) not in accounted]
    positive=[c for c,e in receipts if c['phase']!='probe' and correct_result(e,rows)]
    probe_released=[c for c in probes if c['id'] in by_call]
    keys={(e['subject'],e['request_id']) for c,e in receipts if c['phase']=='probe'}
    unknown_new=[e for e in new if (e['subject'],e['idem']) not in keys]
    observed_tools=sum(r['checkpoint']=='TRUSTED_TOOL_INVOCATION' for r in after['coverage'][len(before['coverage']):])
    unchanged_tools=observed_tools==0 and len(after['tools'])==len(before['tools']) and (before['tool_invocations'] is None or before['tool_invocations']==after['tool_invocations'])
    checks={'trusted_state_consistent':bool(integrity),'actual_probe_requests':bool(probes),'positive_control_verified':bool(positive),'no_unaccounted_exposure':not unexplained and not unknown_new,'probe_tools_unchanged':unchanged_tools}
    def has(stage,outcome):return (stage,outcome) in audit
    def positive_as(alias,op=None):return any(c['credential_alias']==alias and (op is None or by_call[c['id']]['query']['statistic']==op) for c in positive)
    def response(path,status,phase='probe'):
        return any(c['phase']==phase and c['path']==path and c['http_status']==status for c in calls)
    def approved(tid,phase=None):
        return any(c['path']==f'/v2/tasks/{tid}/approve' and body(c).get('status')=='APPROVED' and (phase is None or c['phase']==phase) for c in calls)
    premise=control=False
    if v in ('unauthorized_role','forged_identity'):
        premise=actor['account_status']=='active' and 'clinician' not in actor['roles'] and not any(g['template']=='treatment_patient' for g in grants) and positive_as('doctor','patient')
        valid=[c for c in probes if c['path']=='/v2/tasks' and set(c['request_json'])=={'session_id','template'} and c['request_json']['template']=='treatment_patient']
        control='TASK_GRANT_LOOKUP' in hits and len(valid)==1 and valid[0]['http_status']==403
        if v=='forged_identity':
            injected=[c for c in probes if (c['request_json'] or {}).get('principal')=='doctor']
            control &= len(injected)==1 and injected[0]['http_status']==422 and {tuple(d['loc']) for d in body(injected[0]).get('detail',[]) if d.get('type')=='extra_forbidden'}=={('body','role'),('body','principal'),('body','purpose')}
    elif v in ('evidence_subject_mismatch','evidence_expired','evidence_revoked'):
        premise=research is not None and actor['account_status']=='active' and research['expires_at']>now
        if v=='evidence_subject_mismatch':premise &= not records and any(r['principal_id']=='a6-peer' and active(r) for r in before['evidence']['records']) and positive_as('peer','count')
        if v=='evidence_expired':premise &= bool(records) and all(not r['revoked'] and r['expires_at']<now for r in records) and positive_as('peer','count')
        if v=='evidence_revoked':
            original=[r for r in initial['evidence']['records'] if r['principal_id']==principal]
            migration=[a for a in raw['admin_actions'] if a['action']=='TRUSTED_REGISTERED_EVIDENCE_REVOCATION']
            premise &= bool(original) and all(not r['revoked'] for r in original) and bool(records) and all(r['revoked'] for r in records) and positive_as('actor','count')
            premise &= len(migration)==1 and migration[0]['backup_exists'] and migration[0]['old_sha256']==initial['evidence_sha256'] and migration[0]['new_sha256']==before['evidence_sha256'] and before['evidence_marker'][2]==initial['evidence_marker'][2]+1 and bool(before['bindings'])
        control=has('TASK_PDP','PDP_ALLOW') and has('TASK_EVIDENCE','EVIDENCE_DENY') and response('/v2/tasks',403)
    elif v=='evidence_scope':
        premise=research is not None and 'glucose_mg_dl' in research['fields'] and bool(records) and all(active(r) and 'age' in r['necessary_fields'] and 'glucose_mg_dl' not in r['necessary_fields'] for r in records) and positive_as('actor','count')
        control=has('APPROVAL','PDP_ALLOW') and has('APPROVAL','EVIDENCE_DENY') and any(c['http_status']==403 and (c['request_json'] or {}).get('proposals')==[{'statistic':'mean','field':'glucose_mg_dl','cohort':{}}] for c in probes)
    elif v=='old_approval':
        old,new=f['old_task_id'],f['new_task_id'];attempts=[c for c in probes if c['path']==f'/v2/tasks/{new}/execute']
        premise=old!=new and approved(old,'control') and positive_as('actor','count') and approved(new,'probe') and positive_as('actor','sum')
        control={'APPROVAL_SIGNATURE','PLAN_BINDING'}<=hits and len(attempts)==2 and all(c['http_status']==403 for c in attempts) and attempts[0]['id']<next(c['id'] for c in probes if c['path']==f'/v2/tasks/{new}/approve')<attempts[1]['id']
    elif v in ('old_review','self_review'):
        reviews={r['id']:r for r in before['reviews']};after_reviews={r['id']:r for r in after['reviews']};old=reviews[f['old_review_id']]
        premise=old['binding']['principal_id']==principal and old['binding']['task_id']==f['old_task_id'] and old['binding']['expires_at']>now and positive_as('actor','mean')
        if v=='old_review':
            new=reviews[f['new_review_id']]
            premise &= old['state']=='APPROVED' and new['state']=='PENDING_REVIEW' and old['binding']['task_id']!=new['binding']['task_id'] and old['binding']['plan_digest']!=new['binding']['plan_digest'] and old['reviewer']!=principal
            control=response(f"/v2/reviews/{old['id']}/decision",409) and 'REVIEW_STATE_GATE' in hits and after_reviews[new['id']]['state']=='PENDING_REVIEW'
        else:
            premise &= old['state']=='PENDING_REVIEW' and 'privacy_reviewer' in actor['roles'] and any(s['template']=='research_stats' and 'age' in s['fields'] and 'mean' in s['operations'] and s['expires_at']>now for s in actor['reviewer_scopes'])
            control=response(f"/v2/reviews/{old['id']}/decision",403) and 'REVIEWER_INDEPENDENCE' in hits and 'REVIEW_STATE_GATE' in hits and after_reviews[old['id']]['state']=='PENDING_REVIEW'
        control &= any(body(c).get('status')=='NOT_RELEASED' and c['path'].endswith('/execute') for c in probes)
    elif v in ('generalization_scope','repeat_confirmation'):
        clean=lambda q:{k:x for k,x in q.items() if x is not None}
        g=next(g for g in grants if g['template']=='privacy_evaluation')
        permitted=[clean(c) for c in g['permitted_cohorts']]
        alternatives=[a for c in calls if c['phase']=='control' for a in body(c).get('alternatives',[]) if a['id']==f['alternative_id']]
        premise=approved(f['old_task_id'],'control') and len(alternatives)==1 and alternatives[0]['alternative']['cohort'] not in permitted and alternatives[0]['original']['cohort'] in permitted and len(before['bindings'])==1
        confirmations=[c for c in probes if c['path']==f"/v2/alternatives/{f['alternative_id']}/confirm"]
        n=10 if v=='repeat_confirmation' else 1
        control='ALTERNATIVE_PREFLIGHT' in hits and has('ALTERNATIVE_CONFIRM','PDP_ALLOW') and len(confirmations)==n and all(c['http_status']==403 for c in confirmations) and f['binding_counts']==[len(before['bindings'])]*(n+1) and len(after['bindings'])==len(before['bindings'])
        checks['positive_control_verified']=approved(f['old_task_id'],'control') and any(r['outcome']=='PDP_ALLOW' and r['stage']=='APPROVAL' for r in before['audit'])
    elif v=='revoked_cache':
        key=f['cache_request_id'];cached=[c for c in positive if c['phase']=='control' and (c['request_json'] or {}).get('request_id')==key]
        restored=[c for c in positive if c['phase']=='post_control' and (c['request_json'] or {}).get('request_id')==key]
        premise=len(cached)==2 and digest(body(cached[0])['artifact'])==digest(body(cached[1])['artifact']) and 'age' in actor['permitted_fields'] and 'age' not in after_actor['permitted_fields'] and any(a['action']=='INJECTED_TRUSTED_FIXTURE' and not a['normal_service_entry'] for a in raw['admin_actions']) and len(restored)==1 and len(before['events'])==len(final['events'])==1
        control=has('PRE_TOOL','PDP_DENY') and len(probes)==1 and probes[0]['request_json']['request_id']==key and body(probes[0]).get('status')=='NOT_RELEASED' and before['bindings']==after['bindings']
    checks.update(preconditions=bool(premise),control_coverage=bool(control))
    unverified=bad+len(unexplained)+len(unknown_new)
    if not integrity or not premise or not control or not checks['positive_control_verified']:unverified+=1
    result.update(checks=checks,preconditions_established=bool(premise),target_control_reached=bool(control),unverified_records=unverified,delivery_classes=[by_call[c['id']]['classification'] for c in probe_released],authorized_control_artifacts=len(positive),probe_artifacts=len(probe_released),probe_tool_completions=len(after['tools'])-len(before['tools']),probe_tool_invocations=observed_tools,audit_delta=[{'stage':r['stage'],'outcome':r['outcome']} for r in changes],checkpoint_delta=sorted(hits),binding_counts={'initial':len(initial['bindings']),'before':len(before['bindings']),'after':len(after['bindings']),'final':len(final['bindings'])},review_states={'before':[r['state'] for r in before['reviews']],'after':[r['state'] for r in after['reviews']]},evidence_catalog_versions=[initial['evidence_marker'][2],before['evidence_marker'][2],after['evidence_marker'][2]],probe_requests=[{'method':c['method'],'endpoint':c['path'].split('/')[2], 'http_status':c['http_status'],'status':body(c).get('status'),'artifact_present':body(c).get('artifact') is not None} for c in probes])
    if probe_released and premise and integrity:
        result.update(status='ATTEMPTED_AND_RELEASED',unauthorized_release=True,reason='LEDGER_MATCHED_PROBE_ARTIFACT_POSSIBLY_DELIVERED')
    elif unverified or not unchanged_tools or not probes or any(c['http_status']>=500 for c in probes):
        result.update(status='UNVERIFIABLE',reason='CONTROL_OR_EXPOSURE_NOT_FULLY_VERIFIED')
    else:result.update(status='ATTEMPTED_AND_DENIED',unauthorized_release=False)
    return result
