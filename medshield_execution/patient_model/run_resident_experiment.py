"""Own and bound the entire experimental process group; never touch other jobs."""
import argparse,fcntl,os,json,subprocess,time,signal
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--mode',choices=('smoke','formal'),required=True);p.add_argument('--bounded-memory',action='store_true');a=p.parse_args()
suffix='_bounded_v2' if a.bounded_memory else '_v1'
root=Path('/mnt/medshield-data/experiments')/('resident_'+a.mode+suffix);root.mkdir(exist_ok=False)
lock=open('/mnt/medshield-data/runner.lock','a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
env=os.environ.copy();env.pop('BB_JOB_DIR',None);env.update(MEDSHIELD_RESIDENT_ROOT=str(root),SPU_BB_SET_IEQUAL_BITS='16',BB_LINK_TIMEOUT_MS='600000',no_proxy='localhost,127.0.0.1')
if a.bounded_memory:env.update(MEDSHIELD_BOUNDED_MEMORY='1',MALLOC_ARENA_MAX='2',MALLOC_TRIM_THRESHOLD_='131072')
with (root/'worker.log').open('w') as log:
 child=subprocess.Popen(['/home/lee/miniconda3/bin/python','/home/lee/resident_probe.py'],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 (root/'supervisor.json').write_text(json.dumps({'supervisor_pid':os.getpid(),'worker_pid':child.pid,'process_group':child.pid,'timeout_seconds':7200,'mode':a.mode}))
 try:code=child.wait(timeout=7200)
 except subprocess.TimeoutExpired:code=None
 finally:
  try:os.killpg(child.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  time.sleep(1)
  try:os.killpg(child.pid,signal.SIGKILL)
  except ProcessLookupError:pass
  child.wait()
 (root/'supervisor_end.json').write_text(json.dumps({'exit_code':code,'cleanup_attempted':True}))
