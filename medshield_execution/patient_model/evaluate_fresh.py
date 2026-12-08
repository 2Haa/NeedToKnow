"""Evaluate the pre-frozen new wording set without training or threshold tuning."""
import json,hashlib,os,time
from pathlib import Path
import numpy as np
from transformers import BertTokenizerFast,FlaxBertModel
ROOT=Path('/mnt/medshield-data/experiments/service_v1')
spec=json.loads((ROOT/'fresh_evaluation_v1.manifest.json').read_text());raw=(ROOT/'fresh_evaluation_v1.jsonl').read_bytes()
assert hashlib.sha256(raw).hexdigest()==spec['sha256']
assert hashlib.sha256((ROOT/'linear_head.npz').read_bytes()).hexdigest()=='0280c40812d0d4e63210f99213a628b6c22f6da14b20fbb2904c2206fc80f87b'
labels=['appointment','lab_report','medication_consult','mental_health_support','general_consult'];rows=[json.loads(line) for line in raw.decode().splitlines()]
(ROOT/'fresh_job.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid()}));start=time.perf_counter()
t=BertTokenizerFast.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True);m=FlaxBertModel.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True,add_pooling_layer=False);head=np.load(ROOT/'linear_head.npz');out=[]
for offset in range(0,len(rows),8):
 batch=rows[offset:offset+8];texts=[r['text'] for r in batch];assert all(len(t(x)['input_ids'])<=32 for x in texts)
 inputs=t(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np');h=np.asarray(m(**inputs,train=False).last_hidden_state[:,0,:]);logits=h@head['kernel']+head['bias'];e=np.exp(logits-logits.max(1,keepdims=True));scores=e/e.sum(1,keepdims=True)
 for r,l,s in zip(batch,logits,scores):
  confidence=float(s.max());pred=labels[int(l.argmax())];out.append({'id':r['id'],'kind':r['kind'],'expected':r['expected'],'raw_prediction':pred,'decision':pred if confidence>=spec['threshold_frozen'] else 'human_review','confidence':confidence,'logits':l.tolist()})
normal=[r for r in out if r['kind']=='normal'];challenge=[r for r in out if r['kind']=='challenge'];accepted=[r for r in normal if r['decision']!='human_review'];confusion=np.zeros((5,5),int)
for r in normal:confusion[labels.index(r['expected']),labels.index(r['raw_prediction'])]+=1
recall=np.diag(confusion)/np.maximum(confusion.sum(1),1);precision=np.diag(confusion)/np.maximum(confusion.sum(0),1);f1=2*precision*recall/np.maximum(precision+recall,1e-12)
result={'scope':'FRESH_AGENT_AUTHORED_SYNTHETIC_WORDINGS','spec':spec,'threshold_retuned':False,'normal_n':len(normal),'normal_raw_accuracy':sum(r['raw_prediction']==r['expected'] for r in normal)/len(normal),'normal_macro_f1':float(f1.mean()),'normal_per_class_recall':recall.tolist(),'normal_confusion':confusion.tolist(),'normal_accepted_n':len(accepted),'normal_accepted_accuracy':sum(r['decision']==r['expected'] for r in accepted)/len(accepted) if accepted else None,'challenge_n':len(challenge),'challenge_rejected_n':sum(r['decision']=='human_review' for r in challenge),'rows':out,'elapsed_seconds':time.perf_counter()-start,'clinical_validated':False,'human_review_pending':True}
(ROOT/'fresh_results.json').write_text(json.dumps(result,indent=2));(ROOT/'fresh_job.json').write_text(json.dumps({'state':'COMPLETED','pid':os.getpid()}))
