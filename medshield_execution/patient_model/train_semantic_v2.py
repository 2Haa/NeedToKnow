"""CPU candidate screen with frozen splits; old model/production registry untouched."""
import os,json,hashlib,time,traceback
from pathlib import Path
os.environ.setdefault('OMP_NUM_THREADS','2')
os.environ.setdefault('XLA_FLAGS','--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=2')
ROOT=Path('/mnt/medshield-data/experiments/semantic_v2');ROOT.mkdir(exist_ok=True,parents=True)
def mark(state,**kw):
 p=ROOT/'progress.pending';p.write_text(json.dumps({'state':state,'pid':os.getpid(),**kw}));p.replace(ROOT/'progress.json')

def main():
 mark('STARTING');start=time.perf_counter()
 import numpy as np
 from transformers import BertTokenizerFast,FlaxBertModel
 labels=['appointment','lab_report','medication_consult','mental_health_support','general_consult']
 raw=(ROOT/'data.jsonl').read_bytes();spec=json.loads((ROOT/'manifest.json').read_text());assert hashlib.sha256(raw).hexdigest()==spec['sha256']
 new=[json.loads(x) for x in raw.decode().splitlines()]
 old=[{**r,'kind':'normal','split':'train'} for r in [json.loads(x) for x in (ROOT/'old_data.jsonl').read_text().splitlines()] if r['split']=='train']
 regression=[{**r,'label':r['expected'],'split':'regression'} for r in [json.loads(x) for x in (ROOT/'old_fresh.jsonl').read_text().splitlines()]]
 rows=old+new+regression;datahash=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
 path='/mnt/medshield-data/models/rbt3';tok=BertTokenizerFast.from_pretrained(path,local_files_only=True);model=FlaxBertModel.from_pretrained(path,local_files_only=True,add_pooling_layer=False)
 features={k:[] for k in ('cls1','cls2','cls3','mean3')}
 if (ROOT/'features.npz').exists():
  saved=np.load(ROOT/'features.npz');assert str(saved['datahash'])==datahash
  features={k:saved[k] for k in features}
 else:
  for offset in range(0,len(rows),8):
   batch=rows[offset:offset+8];texts=[r['text'] for r in batch];assert all(len(tok(t)['input_ids'])<=32 for t in texts)
   x=tok(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np')
   out=model(**x,train=False,output_hidden_states=True)
   for depth in (1,2,3):features['cls'+str(depth)].append(np.asarray(out.hidden_states[depth][:,0,:]))
   h=np.asarray(out.last_hidden_state);mask=x['attention_mask'][:,:,None];features['mean3'].append((h*mask).sum(1)/mask.sum(1))
   mark('EXTRACTING',completed=offset+len(batch),total=len(rows))
  features={k:np.concatenate(v).astype(np.float64) for k,v in features.items()};np.savez(ROOT/'features.npz',datahash=datahash,**features)
 y=np.array([labels.index(r['label']) if r['label'] in labels else -1 for r in rows]);split=np.array([r['split'] for r in rows]);tr=(split=='train')&(y>=0);va=(split=='validation')&(y>=0);vc=(split=='validation')&(y<0)
 def metrics(scores,selection):
  pred=scores.argmax(1);cm=np.zeros((5,5),int)
  for a,b in zip(y[selection],pred[selection]):cm[a,b]+=1
  recall=cm.diagonal()/np.maximum(cm.sum(1),1);precision=cm.diagonal()/np.maximum(cm.sum(0),1);f=2*recall*precision/np.maximum(recall+precision,1e-12)
  return {'n':int(selection.sum()),'accuracy':float(np.mean(pred[selection]==y[selection])),'macro_f1':float(f.mean()),'recall':recall.tolist(),'confusion':cm.tolist()}
 def probs(scores):
  e=np.exp(scores-scores.max(1,keepdims=True));return e/e.sum(1,keepdims=True)
 candidates=[];chosen={};teacher=None
 for name in ('cls3','cls2','cls1','mean3'):
  X=features[name];mu=X[tr].mean(0);scale=np.maximum(X[tr].std(0),.01);z=(X-mu)/scale;design=np.column_stack([z[tr],np.ones(tr.sum())]);best=None
  for mix in ([0.,.25,.5] if name in ('cls1','cls2') else [0.]):
   target=np.eye(5)[y[tr]] if mix==0 else (1-mix)*np.eye(5)[y[tr]]+mix*teacher[tr]
   for alpha in (.1,1.,10.,100.):
    W=design.T@np.linalg.solve(design@design.T+alpha*np.eye(tr.sum()),target);kernel=W[:-1]/scale[:,None];bias=W[-1]-mu@kernel;scores=X@kernel+bias;m=metrics(scores,va)
    record={'feature':name,'alpha':alpha,'teacher_score_mix':mix,'validation':m};candidates.append(record)
    ranking=(m['macro_f1'],min(m['recall']),-mix,alpha)
    if best is None or ranking>best[0]:best=(ranking,record,kernel,bias,scores)
  _,record,kernel,bias,scores=best
  if name=='cls3':teacher=scores
  confidence=probs(scores).max(1);pred=scores.argmax(1);thresholds=sorted(set([0.,1.]+confidence[va|vc].tolist()));feasible=[]
  for t in thresholds:
   accepted=va&(confidence>=t);coverage=accepted.sum()/va.sum();accuracy=float(np.mean(pred[accepted]==y[accepted])) if accepted.any() else 0.;rejection=float(np.mean(confidence[vc]<t))
   if coverage>=.6 and accuracy>=.9 and rejection>=.8:feasible.append((coverage,-t,t))
  threshold=max(feasible)[2] if feasible else None
  record={**record,'threshold':threshold,'rejection_gate_feasible':threshold is not None}
  chosen[name]={'record':record,'scores':scores,'kernel':kernel,'bias':bias}
 # Freeze choices BEFORE generating heldout statistics.
 selection={'datahash':datahash,'dataset_spec':spec,'candidates':candidates,'chosen':{k:v['record'] for k,v in chosen.items()},'old_fresh_role':'REGRESSION_ONLY_NEVER_TRAIN_OR_SELECT','model_scope':'FROZEN_ENCODER_DEPTH_AND_LINEAR_HEAD_DISTILLATION_ONLY','production_ready':False}
 (ROOT/'selection_frozen.json').write_text(json.dumps(selection,indent=2))
 results={}
 for name,v in chosen.items():
  scores=v['scores'];conf=probs(scores).max(1);t=v['record']['threshold'];result={'selection':v['record']}
  np.savez(ROOT/('head_'+name+'.npz'),kernel=v['kernel'].astype('float32'),bias=v['bias'].astype('float32'))
  for section in ('heldout','regression'):
   n=(split==section)&(y>=0);c=(split==section)&(y<0);m=metrics(scores,n);accepted=n&(conf>=t) if t is not None else np.zeros(len(y),bool)
   m.update(accepted_n=int(accepted.sum()),accepted_accuracy=float(np.mean(scores.argmax(1)[accepted]==y[accepted])) if accepted.any() else None,challenge_n=int(c.sum()),challenge_rejected_n=int((c&(conf<t)).sum()) if t is not None else None)
   result[section]=m
  result['quality_passed']=result['heldout']['macro_f1']>=.8 and min(result['heldout']['recall'])>=.6 and t is not None
  results[name]=result
 # Also evaluate original deployed head on exactly this heldout set.
 original=np.load('/mnt/medshield-data/experiments/service_v1/linear_head.npz');scores=features['cls3']@original['kernel']+original['bias'];baseline=metrics(scores,(split=='heldout')&(y>=0))
 report={'results':results,'deployed_v1_same_new_heldout':baseline,'human_review_pending':True,'clinical_validated':False,'production_ready':False,'elapsed_seconds':time.perf_counter()-start,'datahash':datahash}
 (ROOT/'results.json').write_text(json.dumps(report,indent=2));mark('COMPLETED',elapsed_seconds=report['elapsed_seconds'])

if __name__=='__main__':
 try:main()
 except Exception:
  mark('FAILED',error=traceback.format_exc());raise
