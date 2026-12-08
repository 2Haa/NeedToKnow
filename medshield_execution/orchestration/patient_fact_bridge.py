"""Pinned service-fact catalogue adapter to frozen HCPG inference mathematics.

Host-only, categorical scope. Does not fabricate clinical facts, invoke an LLM,
authorize disclosure, or maintain another ledger. Missing/mixed snapshots REVIEW.
"""
import hashlib,json
from types import MappingProxyType,SimpleNamespace

FIELDS=frozenset(('service_category','service_subcategory','visit_window'))

class FrozenPatientFactBridge:
    def __init__(self,rows,*,snapshot_sha256,k=5):
        canonical=json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        if hashlib.sha256(canonical.encode()).hexdigest()!=snapshot_sha256:raise ValueError('CATALOGUE_PIN_MISMATCH')
        if type(k) is not int or k<2:raise ValueError('INVALID_IDENTITY_BOUND')
        copied=json.loads(canonical)
        if not copied or len({r['patient_id'] for r in copied})!=len(copied):raise ValueError('INVALID_CATALOGUE')
        if any(set(r)!={'patient_id',*FIELDS} or any(not isinstance(v,str) or not v for v in r.values()) for r in copied):raise ValueError('CATALOGUE_SCHEMA_MISMATCH')
        self.rows=tuple(MappingProxyType(r) for r in copied);self.snapshot=snapshot_sha256;self.k=k
        self.by_patient=MappingProxyType({r['patient_id']:r for r in self.rows})

    def __call__(self,request,values,history):
        from hcpg.evidence import inference_risk,commit_gate
        from hcpg.models import EvidenceRecord
        if request.dataset_snapshot!=self.snapshot or request.patient_pseudonym not in self.by_patient:return 'REVIEW'
        if set(values)!=set(request.fields) or not set(values)<=FIELDS:return 'REVIEW'
        records=[];known={}
        for item in history:
            # Another patient/recipient is a caller binding defect, never new knowledge.
            if item['patient']!=request.patient_pseudonym or item['recipient']!=request.recipient_id:raise ValueError('HISTORY_SUBJECT_MISMATCH')
            if item['snapshot']!=self.snapshot:return 'REVIEW'
            if item['state'] not in ('POTENTIALLY_EXPOSED','DELIVERED'):continue
            payload=json.loads(item['payload_json'])
            if not isinstance(payload,dict) or not set(payload)<=FIELDS:return 'REVIEW'
            for field,value in payload.items():
                if self.by_patient[request.patient_pseudonym][field]!=value:return 'REVIEW'
                if field in known and known[field]!=value:return 'REVIEW'
                known[field]=value
        for field,value in values.items():
            # A trusted result still must match the frozen catalogue's fact scope.
            if self.by_patient[request.patient_pseudonym][field]!=value:return 'REVIEW'
            if field in known and known[field]!=value:return 'REVIEW'
            known[field]=value
        evidence=tuple(EvidenceRecord(fact_id=hashlib.sha256((field+'\0'+value).encode()).hexdigest(),fact_type='qid',entity_ref=request.patient_pseudonym,patient_ref=request.patient_pseudonym,field=field,value=value,source='trusted-service-catalogue-v1',association_basis='pinned-service-catalogue-pseudonym-map',confidence=1,confirmed=True,origin='trusted_tool') for field,value in sorted(known.items()))
        candidate=SimpleNamespace(evidence=evidence)
        if any(commit_gate(e,candidate) is not None for e in evidence):return 'REVIEW'
        records.append({'query':{'statistic':'fact'},'members':[request.patient_pseudonym],'evidence':[e.model_dump() for e in evidence]})
        # Same immutable frozen function as P0; no algebra/identity rule changes.
        return 'DENY' if inference_risk(records,self.rows,k=self.k,attribute=True,identity=True) else 'ALLOW'
