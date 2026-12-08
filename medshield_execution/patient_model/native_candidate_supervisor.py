"""Bounded real worker, global serialization, atomic state, no plaintext fallback."""
import fcntl,json,os,signal,subprocess,time
from pathlib import Path
BASE=Path('/mnt/medshield-data/experiments/service_v1')
root=Path(os.environ.get('BB_JOB_DIR',str(BASE))).resolve()
if 'BB_JOB_DIR' in os.environ:assert root.parent==Path('/mnt/medshield-data/jobs') and root.is_dir()
else:assert root==BASE
job=root/'secure_job.json'
def publish(value):
 p=root/f'secure_job.{os.getpid()}.pending';p.write_text(json.dumps(value));p.replace(job)
lock=open('/mnt/medshield-data/runner.lock','a+')
try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:
 # Never overwrite another active dispatch's state when the same directory is reused.
 try:active=json.loads(job.read_text()).get('state') in ('STARTING','RUNNING')
 except (FileNotFoundError,json.JSONDecodeError):active=False
 if not active:publish({'state':'FAILED','reason':'ENGINE_BUSY'})
 raise SystemExit(2)
timeout=1800
if 'BB_TEST_TIMEOUT_SECONDS' in os.environ:
 assert os.environ.get('BB_TEST_ONLY')=='1' and 'BB_JOB_DIR' in os.environ
 assert json.loads((root/'request.json').read_text())['synthetic_only'] is True
 timeout=int(os.environ['BB_TEST_TIMEOUT_SECONDS']);assert 1<=timeout<=1800
env=os.environ.copy();env.update(SPU_BB_SET_IEQUAL_BITS='16',BB_LINK_TIMEOUT_MS='600000',no_proxy='localhost,127.0.0.1')
env.update(MALLOC_ARENA_MAX='2',MALLOC_TRIM_THRESHOLD_='131072')
publish({'state':'STARTING','supervisor_pid':os.getpid()})
with (root/'secure.log').open('w') as log:
 p=subprocess.Popen(['/home/lee/miniconda3/bin/python','/home/lee/candidate_probe_native_v2.py'],stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
 publish({'state':'RUNNING','pid':p.pid,'pgid':p.pid,'supervisor_pid':os.getpid(),'timeout_seconds':timeout})
 state='FAILED';code=None
 try:code=p.wait(timeout=timeout);state='COMPLETED' if code==0 else 'FAILED'
 except subprocess.TimeoutExpired:state='TIMEOUT'
 finally:
  try:os.killpg(p.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  try:p.wait(timeout=10)
  except subprocess.TimeoutExpired:pass
  time.sleep(1)
  try:os.killpg(p.pid,signal.SIGKILL)
  except ProcessLookupError:pass
  p.wait()
  publish({'state':state,'exit_code':code,'process_group_cleanup_attempted':True,'pid':p.pid,'timeout_seconds':timeout,'test_timeout_override':timeout!=1800})

