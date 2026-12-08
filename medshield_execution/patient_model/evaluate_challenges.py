import json,os,traceback
from pathlib import Path
import numpy as np
from transformers import BertTokenizerFast,FlaxBertModel
root=Path('/mnt/medshield-data/experiments/service_v1');status=root/'challenge_job.json'
status.write_text(json.dumps({'state':'RUNNING','pid':os.getpid()}))
try:
 rows=[json.loads(x) for x in (root/'challenges_v1.jsonl').read_text().splitlines()]
 t=BertTokenizerFast.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True)
 m=FlaxBertModel.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True,add_pooling_layer=False)
 head=np.load(root/'linear_head.npz');threshold=json.loads((root/'metrics.json').read_text())['threshold'];results=[]
 for start in range(0,len(rows),8):
  batch=rows[start:start+8];texts=[r['text'] for r in batch]
  assert all(len(t(text)['input_ids'])<=32 for text in texts)
  x=t(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np')
  h=np.asarray(m(**x,train=False).last_hidden_state[:,0,:]);logits=h@head['kernel']+head['bias'];e=np.exp(logits-logits.max(1,keepdims=True));confidence=(e/e.sum(1,keepdims=True)).max(1)
  for row,c in zip(batch,confidence):results.append({'id':row['id'],'split':row['split'],'reason':row['reason'],'confidence':float(c),'rejected':threshold is None or float(c)<threshold})
 report={'threshold':threshold,'threshold_retuned':False,'rows':results,'heldout':{kind:{'n':sum(r['split']=='heldout' and r['reason']==kind for r in results),'rejected':sum(r['split']=='heldout' and r['reason']==kind and r['rejected'] for r in results)} for kind in ['multi_intent','unrelated','insufficient']},'production_ready':False}
 (root/'challenge_report.json').write_text(json.dumps(report,indent=2));status.write_text(json.dumps({'state':'COMPLETED','pid':os.getpid()}))
except Exception:
 status.write_text(json.dumps({'state':'FAILED','error':traceback.format_exc()}));raise
