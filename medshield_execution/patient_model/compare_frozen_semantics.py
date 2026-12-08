"""Paired evaluation on previously frozen synthetic cases. Never fits a threshold."""
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from transformers import BertConfig, BertTokenizerFast, FlaxBertModel

ROOT=Path('/mnt/medshield-data/experiments')
LABELS=['appointment','lab_report','medication_consult','mental_health_support','general_consult']


def score(matrix, head, cutoff, confidence):
    logits=matrix@head['kernel']+head['bias'];category=logits[:,:5].argmax(1)
    ex=np.exp(logits[:,:5]-logits[:,:5].max(1,keepdims=True));accepted=(ex/ex.sum(1,keepdims=True)).max(1)>=confidence
    if cutoff is not None:accepted&=logits[:,5]<cutoff
    return [(LABELS[int(p)],LABELS[int(p)] if a else 'human_review') for p,a in zip(category,accepted)]


def metrics(rows,pred):
    normal=[i for i,r in enumerate(rows) if r['label'] in LABELS];challenge=set(range(len(rows)))-set(normal)
    accepted=[i for i in normal if pred[i][1]!='human_review'];cm=np.zeros((5,5),int)
    for i in normal:cm[LABELS.index(rows[i]['label']),LABELS.index(pred[i][0])]+=1
    prec=cm.diagonal()/np.maximum(1,cm.sum(0));rec=cm.diagonal()/np.maximum(1,cm.sum(1))
    return {'normal_n':len(normal),'raw_correct':int(cm.trace()),'accepted_n':len(accepted),
            'accepted_correct':sum(pred[i][1]==rows[i]['label'] for i in accepted),
            'challenge_n':len(challenge),'challenge_rejected':sum(pred[i][1]=='human_review' for i in challenge),
            'macro_f1':float(np.mean(2*prec*rec/np.maximum(prec+rec,1e-12))),'confusion':cm.tolist()}


def main():
    out=ROOT/'paired_semantics_v4';out.mkdir(exist_ok=False)
    (out/'progress.json').write_text(json.dumps({'state':'RUNNING','pid':os.getpid()}))
    raw=(ROOT/'semantic_v4/final.jsonl').read_bytes();assert hashlib.sha256(raw).hexdigest()=='27f5689181901cac14253705a0faaf599fbb849756e90697bda84731216cf91a'
    rows=[json.loads(x) for x in raw.splitlines()];smoke=json.loads((ROOT/'resident_smoke_v1/spec.json').read_bytes())
    rows.extend({'id':f'smoke-{i}','text':text,'label':label} for i,(text,label) in enumerate(zip(smoke['texts'],[LABELS[i] for i in (0,2,3,1,4)]+['human_review']*2)))
    modelpath=Path('/mnt/medshield-data/models/rbt3');deploy=modelpath.parent/'service_v4';m=json.loads((deploy/'deployment.json').read_bytes())
    tok=BertTokenizerFast.from_pretrained(modelpath,local_files_only=True);full=FlaxBertModel.from_pretrained(modelpath,add_pooling_layer=False,local_files_only=True)
    cfg=full.config.to_dict();cfg['num_hidden_layers']=2;student=FlaxBertModel(BertConfig.from_dict(cfg),_do_init=False,add_pooling_layer=False)
    params=dict(full.params);params['encoder']={**params['encoder'],'layer':{str(i):params['encoder']['layer'][str(i)] for i in (0,1)}}
    features={3:[],2:[]};error=0.
    for i in range(0,len(rows),8):
        texts=[r['text'] for r in rows[i:i+8]];assert all(len(tok(t)['input_ids'])<=32 for t in texts)
        x=tok(texts,padding='max_length',max_length=32,truncation=False,return_tensors='np');states=full(**x,train=False,output_hidden_states=True).hidden_states
        actual=student(input_ids=x['input_ids'],attention_mask=x['attention_mask'],params=params,train=False).last_hidden_state[:,0,:]
        error=max(error,float(np.max(np.abs(np.asarray(actual)-np.asarray(states[2][:,0,:])))))
        features[3].append(np.asarray(states[3][:,0,:]));features[2].append(np.asarray(actual))
    assert error<=1e-4
    heads={'v1':(3,ROOT/'service_v1/linear_head.npz','0280c40812d0d4e63210f99213a628b6c22f6da14b20fbb2904c2206fc80f87b',None,.30348186793592313)}
    for name,s in m['models'].items():heads[name]=(s['depth'],deploy/s['head_file'],s['head_sha256'],s['rejection_cutoff'],s['confidence_threshold'])
    report={}
    for name,(d,file,digest,cut,confidence) in heads.items():
        assert hashlib.sha256(file.read_bytes()).hexdigest()==digest
        pred=score(np.concatenate(features[d]),np.load(file),cut,confidence)
        report[name]={'frozen_50':metrics(rows[:50],pred[:50]),'common_7':metrics(rows[50:],pred[50:]),
                      'decisions':[{'id':r['id'],'expected':r['label'],'category':p,'decision':a} for r,(p,a) in zip(rows,pred)]}
    result={'scope':'PAIRED_SYNTHETIC_REGRESSION_NO_NEW_HOLDOUT','same_inputs':True,'student_vs_layer2_feature_max_error':error,'models':report}
    (out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));(out/'progress.json').write_text(json.dumps({'state':'COMPLETED','pid':os.getpid()}))

if __name__=='__main__':main()
