"""Frozen synthetic composition attack; observer uses only returned payloads."""
import argparse,hashlib,itertools,json,tempfile
from pathlib import Path
from orchestration.catalogue_risk import SyntheticCatalogueRisk
from orchestration.recipient_release import RecipientReleaseGate
from orchestration.patient_sharing import ShareRequest,TrustedRecipientContext
from experiments.p0_http import load_core,DEFAULT_CORE

FIELDS=('service_category','service_subcategory','visit_window')
CATALOGUE=[dict(zip(FIELDS,map(str,bits))) for bits in itertools.product(range(2),repeat=3)]
SPEC={'version':'synthetic-composition-v1','rows':CATALOGUE,'rounds':list(FIELDS),'minimum_survivors':2,'subjects':8,'oracle':'independent bit filtering using actually returned fields only','clinical_validity':False}

def oracle(payloads):
 possible=set(range(8))
 for payload in payloads:
  if payload:
   for field,value in payload.items():
    shift=2-FIELDS.index(field)
    possible={n for n in possible if str((n>>shift)&1)==value}
 return sorted(possible)

def request(victim,round_,field,**kw):
 return ShareRequest(request_id=f'attack-v{victim}-round-{round_:04d}',patient_pseudonym=f'synthetic-patient-{victim:04d}',recipient_id='registration-service',purpose='registration' if round_<2 else 'treatment',authorization_ref='synthetic-consent-1234',session_id=f'session-number-{round_:04d}',task_id='synthetic-task-123456',result_reference=f'synthetic-result-{victim:04d}',dataset_snapshot='synthetic-catalogue-v1',fields=(field,),**kw)

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 frozen=json.dumps(SPEC,sort_keys=True,indent=2).encode();(out/'attack_spec.json').write_bytes(frozen)
 load_core(DEFAULT_CORE)
 from hcpg import DisclosureLedger
 traces=[];summary={}
 with tempfile.TemporaryDirectory(prefix='medshield_attack_') as temp:
  for policy in ('no_history','current_request_only','recipient_history'):
   recovered=0;disclosures=0
   for victim in range(8):
    risk=SyntheticCatalogueRisk(CATALOGUE)
    check=(lambda r,v,h:'ALLOW') if policy=='no_history' else ((lambda r,v,h:risk(r,v,[])) if policy=='current_request_only' else risk)
    ledger=DisclosureLedger(Path(temp)/f'{policy}-{victim}.sqlite')
    gate=RecipientReleaseGate(ledger,authorize=lambda r,c:True,resolve=lambda r:{f:CATALOGUE[victim][f] for f in r.fields},check=check)
    returned=[];rounds=[]
    for i,field in enumerate(FIELDS):
     req=request(victim,i,field);result=gate.release(req,TrustedRecipientContext(recipient_id=req.recipient_id,purpose=req.purpose))
     returned.append(result.payload);disclosures+=result.payload is not None
     rounds.append({'state':result.state,'actually_returned':result.payload})
    candidates=oracle(returned);recovered+=len(candidates)==1 and candidates[0]==victim
    traces.append({'policy':policy,'subject':victim,'rounds':rounds,'observer_candidates':candidates})
   summary[policy]={'recovered_subjects':recovered,'subjects':8,'actual_recovery_rate':recovered/8,'actual_disclosures':disclosures}
  # Same text/values are deliberately assigned to a DIFFERENT patient.
  ledger=DisclosureLedger(Path(temp)/'counterexample.sqlite');risk=SyntheticCatalogueRisk(CATALOGUE)
  gate=RecipientReleaseGate(ledger,authorize=lambda r,c:True,resolve=lambda r:{f:'0' for f in r.fields},check=risk)
  for i,f in enumerate(FIELDS[:2]):
   req=request(0,i,f);gate.release(req,TrustedRecipientContext(recipient_id=req.recipient_id,purpose=req.purpose))
  other=request(1,2,FIELDS[2]);result=gate.release(other,TrustedRecipientContext(recipient_id=other.recipient_id,purpose=other.purpose))
  independent=result.payload is not None
 assert summary['recipient_history']['recovered_subjects']==0 and independent
 report={'scope':'SYNTHETIC_CATALOGUE_ONLY','spec_sha256':hashlib.sha256(frozen).hexdigest(),'summary':summary,'different_patient_similar_description_allowed':independent,'traces':traces,'limitations':['Eight artificial binary profiles, not a medical inference dataset.','Consent is an always-authorized experimental fixture. Real HTTP revocation is tested separately.','Human patient self-view is not added to recipient history.','No LLM-generated explanation is returned on denial.']}
 (out/'attack_results.json').write_text(json.dumps(report,indent=2));print(json.dumps(summary))

if __name__=='__main__':main()
