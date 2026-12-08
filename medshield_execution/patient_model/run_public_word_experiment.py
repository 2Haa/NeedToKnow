"""Bounded serial pair experiment, cold lifecycle and identical three-layer model."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import re
import subprocess
import time
from process_memory import GroupMemory


def save(path,value):
    tmp=path.with_suffix('.pending');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(path)


def main():
    cli=argparse.ArgumentParser();cli.add_argument('--mode',choices=('pilot','formal'),required=True);cli.add_argument('--native-format',action='store_true');cli.add_argument('--limit-scope',action='store_true');cli.add_argument('--run-id');args=cli.parse_args()
    if args.run_id and not re.fullmatch('[a-zA-Z0-9_-]{1,64}',args.run_id):cli.error('invalid run ID')
    name='public_word_'+args.mode+('_6g_v3' if args.limit_scope else '_native_v2' if args.native_format else '_v1')
    root=Path('/mnt/medshield-data/experiments')/(name+('_'+args.run_id if args.run_id else ''));root.mkdir(exist_ok=False)
    if args.limit_scope:
        cg=Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::',1)[1].lstrip('/')
        limits={k:(cg/k).read_text().strip() for k in ('memory.high','memory.max','memory.swap.max')}
        save(root/'effective_limits.json',limits)
        if [int(limits[k]) for k in ('memory.high','memory.max','memory.swap.max')]!=[5<<30,6<<30,8<<30]:
            save(root/'progress.json',{'state':'FAILED','reason':'CGROUP_LIMIT_NOT_EFFECTIVE','completed':0});return
    lock=open('/mnt/medshield-data/runner.lock','a+')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        save(root/'progress.json',{'state':'STOPPED','reason':'RUNNER_BUSY','completed':0});return
    texts=['今天不方便去了想退预约','想查看已经出的检验结果','突然严重胸痛呼吸困难']
    order=[(0,0,'original'),(0,0,'public_words')] if args.mode=='pilot' else [(i,r,v) for r in range(5) for i in range(3) for v in (('original','public_words') if (i+r)%2==0 else ('public_words','original'))]
    if args.native_format:
        order=[(i,r,'native_words' if v=='public_words' else v) for i,r,v in order]
        if args.mode=='pilot':order=[order[1]] # the same original cold regression already exists
    save(root/'spec.json',{'texts':texts,'order':order,'model':'rbt3-service-v4-d3','fixed_shape':[1,32],'same_head_and_threshold':True,'cold_processes':True,'trusted_input_uses_public_word_table':True,'cpu_variant_error_limit':.01,'secure_error_limit':.05})
    records=[]
    def mark(state,**kw):save(root/'progress.json',{'state':state,'supervisor_pid':os.getpid(),'completed':len(records),**kw})
    for idx,(i,r,v) in enumerate(order):
        if (root/'STOP_AFTER_CURRENT').exists():mark('STOPPED');return
        d=root/f'run_{idx:02d}';d.mkdir();save(d/'case.json',{'text':texts[i],'variant':v})
        env=os.environ.copy();env.pop('BB_JOB_DIR',None);env.update(MEDSHIELD_WORD_RUN=str(d),MALLOC_ARENA_MAX='2',MALLOC_TRIM_THRESHOLD_='131072',SPU_BB_SET_IEQUAL_BITS='16',BB_LINK_TIMEOUT_MS='600000',no_proxy='localhost,127.0.0.1')
        t=time.monotonic()
        with (d/'worker.log').open('w') as log:
            child=subprocess.Popen(['/home/lee/miniconda3/bin/python','/home/lee/public_word_probe.py'],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            mark('RUNNING',index=idx,worker_pid=child.pid,pgid=child.pid,variant=v)
            mem=GroupMemory();mem.group=child.pid
            with mem:
                try:code=child.wait(timeout=1800)
                except subprocess.TimeoutExpired:code=None
                finally:
                    for sig in (signal.SIGTERM,signal.SIGKILL):
                        try:os.killpg(child.pid,sig)
                        except ProcessLookupError:break
                        if sig==signal.SIGTERM:time.sleep(1)
                    child.wait()
        result=json.loads((d/'result.json').read_bytes()) if (d/'result.json').is_file() else {'passed':False}
        result.update(index=idx,sample=i,repeat=r,variant=v,exit_code=code,wall_seconds=time.monotonic()-t,**mem.report())
        if args.limit_scope:
            result['cgroup_events_cumulative']={key:int(val) for key,val in (line.split() for line in (cg/'memory.events').read_text().splitlines())}
            result['memory_limit_bytes']=6<<30
        result['passed']=result['passed'] and code==0;records.append(result);save(root/'results.json',records)
        if not result['passed']:mark('FAILED',failed_index=idx);return
    mark('COMPLETED')

if __name__=='__main__':main()
