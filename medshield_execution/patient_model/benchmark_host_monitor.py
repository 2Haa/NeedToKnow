"""Monitor one owned VMware benchmark, preserving raw results and host memory samples."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4
import re


class MemoryStatus(ctypes.Structure):
    _fields_=[('length',ctypes.c_uint32),('load',ctypes.c_uint32)]+[(name,ctypes.c_uint64) for name in
        ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]


def available_mib():
    status=MemoryStatus();status.length=ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):raise OSError('memory sample failed')
    return status.available//1048576


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--mode',choices=('pilot','formal'),required=True);parser.add_argument('--attach',action='store_true');parser.add_argument('--native-format',action='store_true');parser.add_argument('--limit-scope',action='store_true');parser.add_argument('--run-id');args=parser.parse_args()
    run_id=args.run_id or (None if args.attach else uuid4().hex)
    if run_id and not re.fullmatch('[a-zA-Z0-9_-]{1,64}',run_id):parser.error('invalid run ID')
    if args.limit_scope and (args.mode!='formal' or not args.native_format):parser.error('limited scope requires native formal mode')
    out=args.output.resolve();out.mkdir(exist_ok=False);name='public_word_'+args.mode+('_6g_v3' if args.limit_scope else '_native_v2' if args.native_format else '_v1');root='/mnt/medshield-data/experiments/'+name
    if run_id:root+='_'+run_id
    def call(op,*suffix):
        cmd=['D:/soft1/vmrun.exe','-gu',os.environ['MEDSHIELD_VM_USER'],'-gp',os.environ['MEDSHIELD_VM_PASSWORD'],op,'D:/VMs/Ubuntu 64 位.vmx',*map(str,suffix)]
        try:return subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW).returncode==0
        except subprocess.TimeoutExpired:return False
    def fetch(file):
        pending=out/(file+'.pending')
        if not call('copyFileFromGuestToHost',root+'/'+file,pending):return None
        try:value=json.loads(pending.read_bytes())
        except (ValueError,OSError):return None
        pending.replace(out/file);return value
    def save(**kw):
        p=out/'monitor.pending';p.write_text(json.dumps({'pid':os.getpid(),'guest_root':root,'run_id':run_id,**kw},indent=2));p.replace(out/'monitor.json')
    save(state='PRE_START');available=available_mib()
    if not args.attach and available<1024:save(state='BLOCKED_BEFORE_START',available_mib=available);return
    entry='/home/lee/limited_word_benchmark.py' if args.limit_scope else '/home/lee/run_public_word_experiment.py'
    if not args.attach:
        # Reserve a fresh directory atomically. No previously deployed script is overwritten.
        stage='/mnt/medshield-data/experiments/launcher_'+run_id
        if not call('runProgramInGuest','/usr/bin/mkdir','-m','700',stage):
            save(state='BLOCKED_BEFORE_START',reason='CANNOT_RESERVE_LAUNCHER');return
        files=['run_public_word_experiment.py','process_memory.py']
        if args.limit_scope:files.append('limited_word_benchmark.py')
        for file in files:
            if not call('copyFileFromHostToGuest',Path(__file__).with_name(file),stage+'/'+file):
                save(state='BLOCKED_BEFORE_START',reason='STAGING_FAILED');return
        entry=stage+'/'+entry.rsplit('/',1)[1]
    if not args.attach and not call('runProgramInGuest','-noWait','/home/lee/miniconda3/bin/python',entry,'--mode',args.mode,*(['--native-format'] if args.native_format else []),'--run-id',run_id):
        save(state='DISPATCH_UNCERTAIN');return
    low=0;requested=False;deadline=time.monotonic()+((2 if args.mode=='pilot' else 30)*1805+120)
    last_step=None;unchanged_since=time.monotonic();last_pid_check=0
    while time.monotonic()<deadline:
        free=available_mib();low=low+1 if free<512 else 0
        if low>=3 and not requested:requested=call('runProgramInGuest','/usr/bin/touch',root+'/STOP_AFTER_CURRENT')
        progress=fetch('progress.json') or {}
        step=(progress.get('state'),progress.get('index'),progress.get('completed'),progress.get('worker_pid'))
        if step!=last_step:last_step=step;unchanged_since=time.monotonic()
        now=time.monotonic();pid=progress.get('supervisor_pid')
        if progress.get('state')=='RUNNING' and type(pid) is int and pid>1 and now-unchanged_since>120 and now-last_pid_check>60:
            last_pid_check=now
            # Positive guest confirmation of absence. An RPC error alone proves nothing.
            if call('runProgramInGuest','/usr/bin/test','!','-d',f'/proc/{pid}'):
                fetch('results.json');save(state='RECONCILE_GUEST',reason='SUPERVISOR_NO_LONGER_PRESENT',latest=progress,requested_stop=requested);return
        with (out/'host_memory.jsonl').open('a') as f:f.write(json.dumps({'unix_time':time.time(),'available_mib':free,'guest_completed':progress.get('completed')})+'\n')
        save(state='MONITORING',latest=progress,available_mib=free,requested_stop=requested)
        if progress.get('state') in ('FAILED','STOPPED','COMPLETED'):
            for file in ('results.json','spec.json'):fetch(file)
            if args.limit_scope:fetch('effective_limits.json')
            save(state='ENDED',guest_state=progress.get('state'),available_mib=free,requested_stop=requested);return
        time.sleep(20)
    save(state='RECONCILE_GUEST',requested_stop=requested)

if __name__=='__main__':main()
