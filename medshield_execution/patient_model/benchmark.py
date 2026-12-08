"""Serial real-protocol benchmark. No fabricated RSS or communication counters."""
import os,json,subprocess,time,hashlib
from pathlib import Path
root=Path('/mnt/medshield-data/experiments/service_v1');dest=root/'benchmark_v2';dest.mkdir(exist_ok=False)
head=root/'linear_head.npz';model=Path('/mnt/medshield-data/models/rbt3/flax_model.msgpack')
manifest={'head_sha256':hashlib.sha256(head.read_bytes()).hexdigest(),'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'order':['original','lite']*3,'input_shape':[1,32],'same_input':True,'protocol':'CHEETAH','field':'FM64','fraction_bits':16,'iequal_bits':16,'scope':'single_synthetic_workload_exploratory','p95_limitation':'3 samples per engine cannot estimate reliable tail latency'}
(dest/'manifest.json').write_text(json.dumps(manifest,indent=2))
rows=[]
for i,engine in enumerate(manifest['order']):
 (dest/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid(),'index':i,'engine':engine,'completed':len(rows)}))
 env=os.environ.copy();env['BB_ENGINE']=engine
 prior=root/('secure_result_'+engine+'.json');before=prior.stat().st_mtime_ns if prior.exists() else None
 start=time.perf_counter();subprocess.run(['/home/lee/miniconda3/bin/python','/home/lee/run_secure_probe.py'],env=env,check=True)
 job=json.loads((root/'secure_job.json').read_text());wall=time.perf_counter()-start
 if job['state']!='COMPLETED' or not prior.exists() or prior.stat().st_mtime_ns==before:
  row={'engine':engine,'state':'FAILED','job':job,'wall_seconds':wall}
 else:
  row=json.loads(prior.read_text());row.update(wall_seconds=wall,peak_memory_bytes=None,communication_bytes=None)
 rows.append(row);(dest/f'run_{i:02d}_{engine}.json').write_text(json.dumps(row,indent=2))
 (dest/'results.json').write_text(json.dumps(rows,indent=2))
 if row.get('state')!='COMPLETED' or not row.get('passed',False):break
(dest/'progress.json').write_text(json.dumps({'state':'COMPLETED' if len(rows)==6 and all(r.get('passed') for r in rows) else 'FAILED','pid':os.getpid(),'completed':len(rows)}))

