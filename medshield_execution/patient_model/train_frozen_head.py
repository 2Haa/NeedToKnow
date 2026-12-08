"""Frozen pretrained BERT + fitted linear service head, synthetic prototype only."""
import os,json,time,hashlib,traceback
from pathlib import Path
import numpy as np
ROOT=Path('/mnt/medshield-data/experiments/service_v1');ROOT.mkdir(parents=True,exist_ok=True)
def progress(state,**kw):
 (ROOT/'job.json').write_text(json.dumps(dict(state=state,pid=os.getpid(),**kw),indent=2))
def metrics(y,p,k):
 cm=np.zeros((k,k),dtype=int)
 for a,b in zip(y,p):cm[a,b]+=1
 recall=np.diag(cm)/np.maximum(cm.sum(1),1);precision=np.diag(cm)/np.maximum(cm.sum(0),1)
 f=2*precision*recall/np.maximum(precision+recall,1e-12)
 return dict(n=len(y),accuracy=float(np.mean(y==p)),macro_f1=float(np.mean(f)),recall=recall.tolist(),confusion=cm.tolist())
try:
 progress('STARTING')
 from transformers import BertTokenizerFast,FlaxBertModel
 path='/mnt/medshield-data/models/rbt3'
 tok=BertTokenizerFast.from_pretrained(path,local_files_only=True)
 model=FlaxBertModel.from_pretrained(path,local_files_only=True,add_pooling_layer=False)
 raw=(ROOT/'service_requests_v1.jsonl').read_bytes();rows=[json.loads(s) for s in raw.decode().splitlines()]
 labels=['appointment','lab_report','medication_consult','mental_health_support','general_consult']
 features=[]
 for start in range(0,len(rows),8):
  texts=[r['text'] for r in rows[start:start+8]]
  for text in texts:
   assert len(tok(text)['input_ids'])<=32,'INPUT_TOO_LONG'
  batch=tok(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np')
  values=np.asarray(model(**batch,train=False).last_hidden_state[:,0,:]);assert np.isfinite(values).all()
  features.append(values);progress('EXTRACTING',completed=start+len(texts),total=len(rows))
 X=np.concatenate(features).astype(np.float64);y=np.array([labels.index(r['label']) for r in rows]);split=np.array([r['split'] for r in rows])
 np.savez(ROOT/'features.npz',features=X,labels=y,split=split)
 tr=split=='train';va=split=='validation';te=split=='heldout';mu=X[tr].mean(0);scale=np.maximum(X[tr].std(0),.01);Z=(X-mu)/scale
 train=np.column_stack([Z[tr],np.ones(tr.sum())]);val=np.column_stack([Z[va],np.ones(va.sum())]);targets=np.eye(5)[y[tr]]
 candidates=[];best=None
 for alpha in [.1,1.,10.,100.]:
  W=train.T@np.linalg.solve(train@train.T+alpha*np.eye(len(train)),targets)
  m=metrics(y[va],(val@W).argmax(1),5);candidates.append(dict(alpha=alpha,metrics=m))
  if best is None or m['macro_f1']>best[0]:best=(m['macro_f1'],alpha,W)
 _,alpha,W=best;kernel=W[:-1]/scale[:,None];bias=W[-1]-mu@kernel
 logits=X@kernel+bias;pred=logits.argmax(1)
 np.savez(ROOT/'linear_head.npz',kernel=kernel.astype('float32'),bias=bias.astype('float32'))
 # Threshold selection uses validation only, never heldout.
 e=np.exp(logits-logits.max(1,keepdims=True));confidence=(e/e.sum(1,keepdims=True)).max(1)
 options=[]
 for t in sorted(set([0.0]+confidence[va].tolist())):
  accept=va & (confidence>=t)
  if accept.any() and np.mean(pred[accept]==y[accept])>=.90:options.append((int(accept.sum()),float(t)))
 threshold=max(options,key=lambda z:(z[0],-z[1]))[1] if options else None
 heldout=metrics(y[te],pred[te],5);accepted=te & (confidence>=threshold) if threshold is not None else np.zeros(len(y),bool)
 result=dict(model='hfl/rbt3',revision='0aa0527ff4170f29e1dfd3eb6ef60dc67e1bf75c',method='frozen_encoder_ridge_linear_head',labels=labels,max_tokens=32,dataset_sha256=hashlib.sha256(raw).hexdigest(),alpha=alpha,validation_candidates=candidates,heldout=heldout,threshold=threshold,accepted_heldout_n=int(accepted.sum()),accepted_accuracy=float(np.mean(y[accepted]==pred[accepted])) if accepted.any() else None,prototype_quality_gate=heldout['macro_f1']>=.8 and min(heldout['recall'])>=.6,clinical_validated=False,secure_validated=False,human_review_pending=True,challenge_evaluated=False)
 (ROOT/'metrics.json').write_text(json.dumps(result,indent=2));(ROOT/'predictions.json').write_text(json.dumps([dict(id=r['id'],split=r['split'],label=r['label'],predicted=labels[int(pred[i])],logits=logits[i].tolist()) for i,r in enumerate(rows)],ensure_ascii=False,indent=2))
 progress('COMPLETED',quality_gate=result['prototype_quality_gate'])
except Exception:
 progress('FAILED',error=traceback.format_exc());raise
