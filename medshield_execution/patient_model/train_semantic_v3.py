"""Fit category and eligibility heads; select using validation, freeze, then final once."""
import os,json,time,hashlib,traceback
from pathlib import Path
os.environ.setdefault('OMP_NUM_THREADS','2');os.environ.setdefault('XLA_FLAGS','--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=2')
ROOT=Path('/mnt/medshield-data/experiments/semantic_v3');OLD=ROOT.parent/'semantic_v2'
def mark(state,**kw):
 p=ROOT/'progress.pending';p.write_text(json.dumps({'state':state,'pid':os.getpid(),**kw}));p.replace(ROOT/'progress.json')

def main():
 import numpy as np
 from transformers import BertTokenizerFast,FlaxBertModel
 start=time.perf_counter();mark('STARTING');spec=json.loads((ROOT/'manifest.json').read_text());raw=(ROOT/'data.jsonl').read_bytes();assert hashlib.sha256(raw).hexdigest()==spec['sha256'];extra=[json.loads(x) for x in raw.decode().splitlines()]
 def load(file):return [json.loads(x) for x in file.read_text().splitlines()]
 original=[{**r,'kind':'normal','split':'train'} for r in load(OLD/'old_data.jsonl') if r['split']=='train'];new=load(OLD/'data.jsonl');reg=[{**r,'label':r['expected'],'split':'regression'} for r in load(OLD/'old_fresh.jsonl')];oldrows=original+new+reg
 cached=np.load(OLD/'features.npz');assert str(cached['datahash'])==hashlib.sha256(json.dumps(oldrows,sort_keys=True).encode()).hexdigest()
 tok=BertTokenizerFast.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True);model=FlaxBertModel.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True,add_pooling_layer=False);parts={k:[] for k in ('cls3','cls2')}
 for i in range(0,len(extra),8):
  texts=[r['text'] for r in extra[i:i+8]];assert all(len(tok(t)['input_ids'])<=32 for t in texts)
  x=tok(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np');out=model(**x,train=False,output_hidden_states=True)
  for name in parts:parts[name].append(np.asarray(out.hidden_states[int(name[-1])][:,0,:]))
  mark('EXTRACTING',completed=i+len(texts),total=len(extra))
 Xs={k:np.concatenate([cached[k],np.concatenate(v)]).astype(np.float64) for k,v in parts.items()};rows=oldrows+extra
 labels=['appointment','lab_report','medication_consult','mental_health_support','general_consult'];y=np.array([labels.index(r['label']) if r['label'] in labels else -1 for r in rows]);splits=np.array([r['split'] for r in rows]);train=splits=='train';normal=train&(y>=0);val=splits=='validation';vn=val&(y>=0);vc=val&(y<0)
 np.savez(ROOT/'features.npz',**Xs);(ROOT/'rows.json').write_text(json.dumps(rows,ensure_ascii=False))
 def stats(scores,mask):
  p=scores.argmax(1);cm=np.zeros((5,5),int)
  for a,b in zip(y[mask],p[mask]):cm[a,b]+=1
  r=cm.diagonal()/np.maximum(cm.sum(1),1);q=cm.diagonal()/np.maximum(cm.sum(0),1)
  return {'n':int(mask.sum()),'accuracy':float(np.mean(y[mask]==p[mask])),'macro_f1':float(np.mean(2*r*q/np.maximum(r+q,1e-12))),'recall':r.tolist(),'confusion':cm.tolist()}
 def fit(X,mask,target,alpha):
  mu=X[mask].mean(0);scale=np.maximum(X[mask].std(0),.01);design=np.column_stack([(X[mask]-mu)/scale,np.ones(mask.sum())]);W=design.T@np.linalg.solve(design@design.T+alpha*np.eye(mask.sum()),target);K=W[:-1]/scale[:,None];b=W[-1]-mu@K;return K,b
 selected={};teacher=None
 for name,X in Xs.items():
  best=None
  for mix in ([0.] if name=='cls3' else [0.,.25,.5]):
   target=np.eye(5)[y[normal]] if mix==0 else (1-mix)*np.eye(5)[y[normal]]+mix*teacher[normal]
   for alpha in (.1,1.,10.,100.):
    K,b=fit(X,normal,target,alpha);scores=X@K+b;m=stats(scores,vn);rank=(m['macro_f1'],min(m['recall']),-mix,alpha)
    if best is None or rank>best[0]:best=(rank,K,b,scores,{'alpha':alpha,'teacher_mix':mix,'validation':m})
  _,K,b,scores,record=best
  if name=='cls3':teacher=scores
  e=np.exp(scores-scores.max(1,keepdims=True));conf=(e/e.sum(1,keepdims=True)).max(1);pred=scores.argmax(1);choices=[]
  for alpha in (.1,1.,10.,100.):
   A,c=fit(X,train,(y[train]<0).astype(float)[:,None],alpha);risk=(X@A+c)[:,0]
   for t in (0.,.2,.25,.3,.35,.4,.45,.5):
    for cutoff in sorted(set(risk[val].tolist())):
     accept=(conf>=t)&(risk<cutoff);accepted=accept&vn;coverage=accepted.sum()/vn.sum();acc=float(np.mean(pred[accepted]==y[accepted])) if accepted.any() else 0.;rejection=float(np.mean(~accept[vc]))
     if coverage>=.6 and acc>=.9 and rejection>=.8:choices.append(((coverage,acc,rejection,alpha),A,c,{'aux_alpha':alpha,'confidence_threshold':t,'rejection_cutoff':cutoff,'validation_coverage':coverage,'validation_accepted_accuracy':acc,'validation_challenge_rejection':rejection}))
  gate=max(choices,key=lambda z:z[0]) if choices else None
  if gate:
   _,A,c,gate_record=gate;combined=np.column_stack([K,A]);bias=np.concatenate([b,c]);np.savez(ROOT/('head_'+name+'.npz'),kernel=combined.astype('float32'),bias=bias.astype('float32'))
  else:gate_record=None;A=c=None
  selected[name]={'scores':scores,'aux':None if A is None else (X@A+c)[:,0],'record':{**record,'gate':gate_record,'rejection_gate_feasible':gate is not None}}
 # Heldout below is already a development regression; final remains untouched until here.
 (ROOT/'selection_frozen.json').write_text(json.dumps({'spec':spec,'selected':{k:v['record'] for k,v in selected.items()},'model_scope':'FROZEN_ENCODER_PLUS_CATEGORY_AND_ELIGIBILITY_HEADS'},indent=2))
 report={}
 for name,v in selected.items():
  scores=v['scores'];g=v['record']['gate'];e=np.exp(scores-scores.max(1,keepdims=True));confidence=(e/e.sum(1,keepdims=True)).max(1);accept=(confidence>=g['confidence_threshold'])&(v['aux']<g['rejection_cutoff']) if g else np.zeros(len(y),bool);r={'selection':v['record']}
  for split in ('final','heldout','regression'):
   n=(splits==split)&(y>=0);c=(splits==split)&(y<0);accepted=accept&n;m=stats(scores,n);m.update(accepted_n=int(accepted.sum()),coverage=float(accepted.sum()/n.sum()),accepted_accuracy=float(np.mean(scores.argmax(1)[accepted]==y[accepted])) if accepted.any() else None,challenge_n=int(c.sum()),challenge_rejected_n=int((c&~accept).sum()) if g else None)
   m['quality_passed']=bool(g and m['macro_f1']>=.8 and min(m['recall'])>=.6 and m['coverage']>=.6 and (m['accepted_accuracy'] or 0)>=.9 and m['challenge_rejected_n']/m['challenge_n']>=.8);r[split]=m
  report[name]=r
 result={'candidates':report,'final_scope':'PRE_FROZEN_NEW_SYNTHETIC_NOT_HUMAN_INDEPENDENT','production_ready':False,'elapsed_seconds':time.perf_counter()-start,'old_heldout_is_development_regression':True}
 (ROOT/'results.json').write_text(json.dumps(result,indent=2));mark('COMPLETED',elapsed_seconds=result['elapsed_seconds'])

if __name__=='__main__':
 try:main()
 except Exception:mark('FAILED',error=traceback.format_exc());raise
