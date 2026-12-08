import json,math
from pathlib import Path
root=Path('output/收尾执行_20261109');normal=json.loads((root/'T03_predictions.json').read_text());challenge=json.loads((root/'T03_challenge_report.json').read_text())['rows']
for r in normal:
 z=r['logits'];e=[math.exp(v-max(z)) for v in z];r['confidence']=max(e)/sum(e)
val=[r for r in normal if r['split']=='validation'];cv=[r for r in challenge if r['split']=='validation'];options=[]
for t in sorted({0.,1.}|{r['confidence'] for r in val+cv}):
 accepted=[r for r in val if r['confidence']>=t];reject=sum(r['confidence']<t for r in cv)/len(cv)
 acc=sum(r['label']==r['predicted'] for r in accepted)/len(accepted) if accepted else None
 if accepted and acc>=.9 and reject>=.8:options.append({'threshold':t,'normal_coverage':len(accepted)/len(val),'accuracy':acc,'challenge_rejection':reject})
chosen=max(options,key=lambda r:(r['normal_coverage'],-r['threshold'])) if options else None
report={'version':'rejection-policy-v2','method':'validation_only_threshold','validation_requirements':{'accepted_accuracy':.9,'challenge_rejection':.8},'chosen':chosen,'fallback':'human_review_all' if not chosen else None,'heldout_previously_observed':True,'limitation':'Existing holdout is not fresh confirmatory evidence after policy redesign; fresh test needed'}
if chosen:
 t=chosen['threshold'];nh=[r for r in normal if r['split']=='heldout'];ch=[r for r in challenge if r['split']=='heldout'];a=[r for r in nh if r['confidence']>=t]
 report['existing_holdout_exploratory']={'normal_accepted':len(a),'normal_total':len(nh),'accepted_correct':sum(r['label']==r['predicted'] for r in a),'challenge_rejected':sum(r['confidence']<t for r in ch),'challenge_total':len(ch)}
(root/'T03_rejection_calibration_v2.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
