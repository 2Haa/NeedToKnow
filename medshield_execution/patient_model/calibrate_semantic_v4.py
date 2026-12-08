"""Conservative validation-only recalibration of fixed v3 heads; no retraining."""
import json,hashlib,os,time,traceback
from pathlib import Path
ROOT=Path('/mnt/medshield-data/experiments/semantic_v4');OLD=ROOT.parent/'semantic_v3'
def mark(state,**kw):(ROOT/'progress.json').write_text(json.dumps({'state':state,'pid':os.getpid(),**kw}))
def main():
 import numpy as np
 from transformers import BertTokenizerFast,FlaxBertModel
 mark('STARTING');raw=(ROOT/'final.jsonl').read_bytes();spec=json.loads((ROOT/'manifest.json').read_text());assert hashlib.sha256(raw).hexdigest()==spec['sha256']
 rows=json.loads((OLD/'rows.json').read_text());features=np.load(OLD/'features.npz');labels=['appointment','lab_report','medication_consult','mental_health_support','general_consult'];y=np.array([labels.index(r['label']) if r['label'] in labels else -1 for r in rows]);validation=np.array([r['split']=='validation' for r in rows]);vn=validation&(y>=0);vc=validation&(y<0)
 frozen={}
 for name in ('cls3','cls2'):
  h=np.load(OLD/('head_'+name+'.npz'));scores=features[name]@h['kernel']+h['bias'];pred=scores[:,:5].argmax(1);options=[]
  for cutoff in sorted(set(scores[validation,5].tolist())):
   accepted=vn&(scores[:,5]<cutoff);coverage=accepted.sum()/vn.sum();acc=float(np.mean(pred[accepted]==y[accepted])) if accepted.any() else 0.;reject=float(np.mean(scores[vc,5]>=cutoff))
   if coverage>=.6 and acc>=.9 and reject>=.8:options.append((cutoff,coverage,acc,reject))
  choice=min(options) if options else None
  frozen[name]={'confidence_threshold':0.,'rejection_cutoff':choice[0] if choice else None,'validation':{'coverage':choice[1],'accepted_accuracy':choice[2],'challenge_rejection':choice[3]} if choice else None,'head_sha256':hashlib.sha256((OLD/('head_'+name+'.npz')).read_bytes()).hexdigest()}
 (ROOT/'selection_frozen.json').write_text(json.dumps({'selected':frozen,'rule':'smallest cutoff satisfying validation constraints','old_v3_final_is_development':True,'spec':spec},indent=2))
 # No final data has been evaluated before the choices above are frozen.
 final=[json.loads(x) for x in raw.decode().splitlines()];tok=BertTokenizerFast.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True);model=FlaxBertModel.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True,add_pooling_layer=False);xs={k:[] for k in frozen}
 for i in range(0,len(final),8):
  texts=[r['text'] for r in final[i:i+8]];assert all(len(tok(t)['input_ids'])<=32 for t in texts)
  out=model(**tok(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np'),train=False,output_hidden_states=True)
  for name in xs:xs[name].append(np.asarray(out.hidden_states[int(name[-1])][:,0,:]))
 yy=np.array([labels.index(r['label']) if r['label'] in labels else -1 for r in final]);normal=yy>=0;report={}
 for name,ch in frozen.items():
  h=np.load(OLD/('head_'+name+'.npz'));scores=np.concatenate(xs[name])@h['kernel']+h['bias'];pred=scores[:,:5].argmax(1);cut=ch['rejection_cutoff'];accept=scores[:,5]<cut if cut is not None else np.zeros(len(final),bool);cm=np.zeros((5,5),int)
  for a,b in zip(yy[normal],pred[normal]):cm[a,b]+=1
  rec=cm.diagonal()/np.maximum(cm.sum(1),1);pre=cm.diagonal()/np.maximum(cm.sum(0),1);f=float(np.mean(2*rec*pre/np.maximum(rec+pre,1e-12)));accepted=normal&accept
  m={'normal_n':int(normal.sum()),'normal_accuracy':float(np.mean(pred[normal]==yy[normal])),'macro_f1':f,'recall':rec.tolist(),'confusion':cm.tolist(),'accepted_n':int(accepted.sum()),'coverage':float(accepted.sum()/normal.sum()),'accepted_accuracy':float(np.mean(pred[accepted]==yy[accepted])) if accepted.any() else None,'challenge_n':int((~normal).sum()),'challenge_rejected_n':int((~normal&~accept).sum()),'selection':ch}
  m['quality_passed']=bool(cut is not None and f>=.8 and min(rec)>=.6 and m['coverage']>=.6 and (m['accepted_accuracy'] or 0)>=.9 and m['challenge_rejected_n']/m['challenge_n']>=.8)
  m['rows']=[{'id':r['id'],'expected':r['label'],'raw_prediction':labels[int(p)],'decision':labels[int(p)] if ac else 'human_review','reject_score':float(sc[5])} for r,p,ac,sc in zip(final,pred,accept,scores)];report[name]=m
 (ROOT/'results.json').write_text(json.dumps({'scope':'NEW_AGENT_AUTHORED_FINAL_NOT_CLINICAL','candidates':report,'production_ready':False},indent=2));mark('COMPLETED')
if __name__=='__main__':
 try:main()
 except Exception:mark('FAILED',error=traceback.format_exc());raise
