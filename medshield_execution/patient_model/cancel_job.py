"""Cancel only the worker group belonging to the explicitly bound job directory."""
import json,os,signal,sys,time
from pathlib import Path
root=Path(sys.argv[1]).resolve();assert root.parent==Path('/mnt/medshield-data/jobs')
try:
 status=json.loads((root/'secure_job.json').read_text());pid=status.get('pid')
 if status['state']=='COMPLETED':raise RuntimeError('ALREADY_COMPLETED_RECONCILE_RESULT')
 if not isinstance(pid,int) or pid<=1:raise RuntimeError('NO_WORKER_IDENTITY')
 expected=('BB_JOB_DIR='+str(root)).encode()
 verified_members=set()
 def live_members():
  members=[]
  for proc in Path('/proc').iterdir():
   if not proc.name.isdigit():continue
   try:
    stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
    # Zombies have stopped executing and cannot hold sockets or compute.
    if int(stat[2])!=pid or stat[0]=='Z':continue
    identity=(int(proc.name),stat[19])  # PID plus kernel start time prevents PID reuse.
    # A verified process may lose /proc/environ access while exiting after TERM.
    # Keep counting it as alive until exit, rather than losing its bound identity.
    if identity not in verified_members:
     if expected not in (proc/'environ').read_bytes().split(b'\0'):raise RuntimeError('GROUP_IDENTITY_MISMATCH')
     verified_members.add(identity)
    members.append(int(proc.name))
   except (FileNotFoundError,ProcessLookupError):continue
   except PermissionError:
    # /proc/environ can become unreadable between stat and process exit.
    try:
     current=(proc/'stat').read_text().rsplit(')',1)[1].split()
     if current[0]=='Z' or int(current[2])!=pid:continue
    except (FileNotFoundError,ProcessLookupError):continue
    raise RuntimeError('LIVE_GROUP_IDENTITY_UNREADABLE')
  return members
 for sig in (signal.SIGTERM,signal.SIGKILL):
  if not live_members():break
  try:os.killpg(pid,sig)
  except ProcessLookupError:pass
  # The supervisor also reaps nodes. Wait for the whole group, not just its leader.
  for _ in range(100):
   if not live_members():break
   time.sleep(.1)
 if live_members():raise RuntimeError('CHILDREN_STILL_RUNNING')
 (root/'cancel_ack.json').write_text(json.dumps({'state':'CANCELLED','job_id':json.loads((root/'request.json').read_text())['job_id']}))
except Exception as exc:
 (root/"cancel_error.json").write_text(json.dumps({"error_type":type(exc).__name__,"error":str(exc)}))
 raise
