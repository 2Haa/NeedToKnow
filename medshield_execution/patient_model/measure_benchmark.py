"""Six serial real runs with sampled, socket-attributed two-party memory.
Communication stays rounded MiB as reported by upstream, never invented bytes.
"""
import json,os,re,subprocess,time,hashlib,statistics
from pathlib import Path
ROOT=Path('/mnt/medshield-data/experiments/service_v1')
DEST=ROOT/'benchmark_v3';DEST.mkdir(exist_ok=False)
ORDER=['original','lite']*3
SPEC={'version':'benchmark-v3','order':ORDER,'input_shape':[1,32],'input_mode':'additive_uint16_explicit_mod','head_sha256':hashlib.sha256((ROOT/'linear_head.npz').read_bytes()).hexdigest(),'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'iequal_bits':16,'memory_sample_interval_seconds':.5,'startup':'fresh process and nodes each run; OS cache not reset','warm_worker_supported':False,'workloads':1,'synthetic_only':True,'p95_caveat':'Three observations per engine are insufficient for reliable tail estimates.'}
(DEST/'manifest.json').write_text(json.dumps(SPEC,indent=2))
def atomic(path,value):
 temp=path.with_suffix('.pending');temp.write_text(json.dumps(value,indent=2));temp.replace(path)
def sample(group):
 inodes={}
 for table in ('/proc/net/tcp','/proc/net/tcp6'):
  for line in Path(table).read_text().splitlines()[1:]:
   f=line.split();port=int(f[1].rsplit(':',1)[1],16)
   if f[3]=='0A' and port in (61320,61321):inodes[f[9]]=port
 group_rss=0;parties={};members=0
 for proc in Path('/proc').iterdir():
  if not proc.name.isdigit():continue
  try:
   stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
   if int(stat[2])!=group or stat[0]=='Z':continue
   rss=int((proc/'statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE');group_rss+=rss;members+=1
   ports=set()
   for fd in (proc/'fd').iterdir():
    try:
     link=os.readlink(fd)
     if link.startswith('socket:[') and link[8:-1] in inodes:ports.add(inodes[link[8:-1]])
    except (FileNotFoundError,PermissionError):pass
   for port in ports:parties.setdefault(port,[]).append((int(proc.name),rss))
  except (FileNotFoundError,ProcessLookupError,PermissionError):pass
 # Ambiguous ownership is missing, not zero. Sum simultaneous RSS of both nodes.
 two=sum(v[0][1] for v in parties.values()) if set(parties)=={61320,61321} and all(len(v)==1 for v in parties.values()) else None
 return {'group_rss_bytes':group_rss,'two_party_rss_bytes':two,'group_members':members}
rows=[]
for index,engine in enumerate(ORDER):
 if (DEST/'STOP_AFTER_CURRENT').exists():break
 env=os.environ.copy();env.update(BB_ENGINE=engine,BB_SHARE_PROBE='1')
 old=ROOT/('secure_result_'+engine+'_shares16.json');before=old.stat().st_mtime_ns if old.exists() else None
 atomic(DEST/'progress.json',{'state':'RUNNING','supervisor_pid':os.getpid(),'index':index,'engine':engine,'completed':len(rows)})
 begin=time.perf_counter();p=subprocess.Popen(['/home/lee/miniconda3/bin/python','/home/lee/run_secure_probe.py'],env=env)
 samples=[]
 while p.poll() is None:
  try:
   status=json.loads((ROOT/'secure_job.json').read_text());group=status.get('pid')
   if status.get('state')=='RUNNING' and isinstance(group,int):samples.append(sample(group))
  except (FileNotFoundError,json.JSONDecodeError):pass
  time.sleep(.5)
 wall=time.perf_counter()-begin;status=json.loads((ROOT/'secure_job.json').read_text())
 if status['state']=='COMPLETED' and old.exists() and old.stat().st_mtime_ns!=before:row=json.loads(old.read_text())
 else:row={'engine':engine,'state':'FAILED','passed':False,'status':status}
 valid=[s['two_party_rss_bytes'] for s in samples if s['two_party_rss_bytes'] is not None]
 text=(ROOT/'secure.log').read_text(errors='replace')
 links=[{'sent_MiB_rounded':float(a),'received_MiB_rounded':float(b),'send_actions':int(c)} for a,b,c in re.findall(r'Link details: total send MiB ([\d.]+), recv MiB ([\d.]+), send actions (\d+)',text)]
 row.update(wall_seconds=wall,sampled_two_party_peak_rss_bytes=max(valid) if valid else None,sampled_process_group_peak_rss_bytes=max((s['group_rss_bytes'] for s in samples),default=None),memory_samples=len(samples),two_party_attributed_samples=len(valid),upstream_link_reports=links,communication_bytes=None,communication_note='Upstream rounds each party link counter to MiB; no exact-byte claim. Shared pages are double counted in summed RSS; .5s sampling can miss peaks.')
 rows.append(row);atomic(DEST/f'run_{index:02d}_{engine}.json',row);atomic(DEST/'results.json',rows)
 (DEST/f'run_{index:02d}_{engine}.log').write_text(text)
 if not row.get('passed'):break
summary={}
for engine in ('original','lite'):
 subset=[r for r in rows if r['engine']==engine];success=[r for r in subset if r.get('passed')];values=sorted(r['spu_seconds'] for r in success)
 summary[engine]={'attempts':len(subset),'successes':len(success),'failures':len(subset)-len(success),'p50_seconds':statistics.median(values) if values else None,'p95_nearest_rank_seconds':values[-1] if values else None,'p95_reliable':False}
atomic(DEST/'summary.json',{'engines':summary,'scope':'ONE_SYNTHETIC_WORKLOAD_EXPLORATORY','stable_speedup_established':False})
atomic(DEST/'progress.json',{'state':'COMPLETED' if len(rows)==6 and all(r.get('passed') for r in rows) else 'STOPPED_OR_FAILED','supervisor_pid':os.getpid(),'completed':len(rows)})
