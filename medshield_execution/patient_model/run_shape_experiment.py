"""Serial, bounded experiments, fixed order before execution, global VM lock."""
import argparse,fcntl,json,os,signal,subprocess,time,re,statistics
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--mode',choices=('pilot','formal'),required=True);a=p.parse_args()
 root=Path('/mnt/medshield-data/experiments')/('shape_'+a.mode+'_v1');root.mkdir(exist_ok=False)
 lock=open('/mnt/medshield-data/runner.lock','a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 texts=['我想预约明天的门诊','我想查看化验单','最近焦虑想找人聊聊']
 order=[(0,0,32,False),(0,0,16,False),(0,0,16,True)] if a.mode=='pilot' else [(sample,repeat,length,False) for repeat in range(5) for sample in range(3) for length in ((32,16) if (repeat+sample)%2==0 else (16,32))]
 spec={'mode':a.mode,'texts':texts,'order':order,'reference':'deployed_v1_same_weights_exp8','cold_processes':True,'cpu_reference_preserved':True,'timing_eligible_only_if_all_numerics_pass':True,'formal_success_gate':'median reduction >=20%; >=80% paired wins; each workload median improves; no extra failures; N=15 pairs','no_claim_for_inputs_over_16_tokens':True}
 (root/'spec.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2));rows=[]
 def mark(state,**kw):
  tmp=root/'progress.pending';tmp.write_text(json.dumps({'state':state,'supervisor_pid':os.getpid(),'completed':len(rows),**kw}));tmp.replace(root/'progress.json')
 mark('STARTING')
 for index,(sample,repeat,length,lite) in enumerate(order):
  if (root/'STOP_AFTER_CURRENT').exists():mark('STOPPED_BY_OPERATOR');return
  out=root/f'run_{index:02d}';out.mkdir();(out/'case.json').write_text(json.dumps({'text':texts[sample],'length':length,'cls_lite':lite}))
  env=os.environ.copy();env.pop('BB_JOB_DIR',None);env.update(MEDSHIELD_SHAPE_RUN=str(out),SPU_BB_SET_IEQUAL_BITS='16',BB_LINK_TIMEOUT_MS='600000',no_proxy='localhost,127.0.0.1')
  begin=time.perf_counter()
  with (out/'worker.log').open('w') as log:
   child=subprocess.Popen(['/home/lee/miniconda3/bin/python','/home/lee/shape_probe.py'],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);mark('RUNNING',index=index,worker_pid=child.pid,process_group=child.pid)
   try:code=child.wait(timeout=1800)
   except subprocess.TimeoutExpired:code=None
   finally:
    try:os.killpg(child.pid,signal.SIGTERM)
    except ProcessLookupError:pass
    time.sleep(1)
    try:os.killpg(child.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    child.wait()
  result=json.loads((out/'result.json').read_text()) if (out/'result.json').exists() else {'passed':False}
  result.update(index=index,sample=sample,repeat=repeat,exit_code=code,wall_seconds=time.perf_counter()-begin)
  result['passed']=result['passed'] and code==0
  log=(out/'worker.log').read_text(errors='replace');result['link_reports_rounded_MiB']=[{'sent':float(x),'received':float(y)} for x,y in re.findall(r'Link details: total send MiB ([\d.]+), recv MiB ([\d.]+)',log)];result['exact_protocol_bytes']=None
  rows.append(result);(root/'results.json').write_text(json.dumps(rows,indent=2))
  if not result['passed']:mark('FAILED',failed_index=index);return
 mark('COMPLETED');summary={'count':len(rows),'all_passed':all(r['passed'] for r in rows),'stable_speedup_established':False}
 if a.mode=='formal':
  base=[r['spu_seconds'] for r in rows if r['length']==32];short=[r['spu_seconds'] for r in rows if r['length']==16]
  pairs=[{r['length']:r for r in rows if r['sample']==s and r['repeat']==rep} for rep in range(5) for s in range(3)]
  wins=sum(p[16]['spu_seconds']<p[32]['spu_seconds'] for p in pairs);reduction=1-statistics.median(short)/statistics.median(base)
  per_sample={str(s):{str(n):statistics.median([r['spu_seconds'] for r in rows if r['sample']==s and r['length']==n]) for n in (16,32)} for s in range(3)}
  summary.update(paired_wins=wins,pairs=15,median_reduction=reduction,secure_p50={'32':statistics.median(base),'16':statistics.median(short)},per_sample=per_sample,stable_speedup_established=reduction>=.2 and wins>=12 and all(v['16']<v['32'] for v in per_sample.values()),scope='ONLY_THREE_SHORT_SYNTHETIC_WORKLOADS_COLOCATED_VM')
 (root/'summary.json').write_text(json.dumps(summary,indent=2))

if __name__=='__main__':main()
