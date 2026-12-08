"""Sharing extends the existing anchored ledger; it never creates another DB.
Dependencies authorize/resolve/check are trusted-host functions, never LLM tools.
No default permissive resolver or risk checker is supplied.
"""
import hashlib,json,time,secrets
from .patient_sharing import ShareRequest,TrustedRecipientContext,ShareOutcome

def canonical(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))

class RecipientReleaseGate:
    def __init__(self,ledger,*,authorize,resolve,check):
        self.ledger=ledger;self.authorize=authorize;self.resolve=resolve;self.check=check
        with ledger.tx() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS patient_shares(
              event_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
              patient TEXT NOT NULL, recipient TEXT NOT NULL, purpose TEXT NOT NULL,
              snapshot TEXT NOT NULL, state TEXT NOT NULL, fields_json TEXT NOT NULL,
              payload_json TEXT, request_json TEXT NOT NULL, created REAL NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS patient_share_history ON patient_shares(patient,recipient,state)')

    def release(self,request,context):
        r=ShareRequest.model_validate(request);c=TrustedRecipientContext.model_validate(context)
        if (r.recipient_id,r.purpose)!=(c.recipient_id,c.purpose):raise PermissionError('RECIPIENT_BINDING_MISMATCH')
        if not self.authorize(r,c):raise PermissionError('CURRENT_PATIENT_CONSENT_REQUIRED')
        fp=hashlib.sha256(canonical(r.model_dump(mode='json')).encode()).hexdigest()
        with self.ledger.tx() as db:
            old=db.execute('SELECT * FROM patient_shares WHERE request_id=?',(r.request_id,)).fetchone()
            if old:
                if old['fingerprint']!=fp:raise ValueError('SHARE_IDEMPOTENCY_CONFLICT')
                # Replay is another delivery: current consent was checked above.
                return ShareOutcome(state=old['state'],event_id=old['event_id'],payload=json.loads(old['payload_json']) if old['payload_json'] else None)
            resolved=self.resolve(r)  # Must verify result/task/patient/snapshot binding before returning.
            if not isinstance(resolved,dict) or set(resolved)!=set(r.fields) or not all(isinstance(v,str) for v in resolved.values()):
                raise ValueError('INVALID_TRUSTED_RESULT')
            # Same recipient learns across purposes and snapshots; neither resets history.
            history=[dict(row) for row in db.execute("SELECT * FROM patient_shares WHERE patient=? AND recipient=? AND state IN ('POTENTIALLY_EXPOSED','DELIVERED')",(r.patient_pseudonym,r.recipient_id))]
            verdict=self.check(r,resolved,history)
            if verdict not in ('ALLOW','DENY','REVIEW'):raise ValueError('INVALID_RISK_VERDICT')
            if not self.authorize(r,c):raise PermissionError('CONSENT_REVOKED')
            state={'ALLOW':'POTENTIALLY_EXPOSED','DENY':'DENIED','REVIEW':'REVIEW'}[verdict]
            payload=resolved if verdict=='ALLOW' else None;event=secrets.token_hex(16)
            db.execute('INSERT INTO patient_shares VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(event,r.request_id,fp,r.patient_pseudonym,r.recipient_id,r.purpose,r.dataset_snapshot,state,canonical(list(r.fields)),canonical(payload) if payload is not None else None,canonical(r.model_dump(mode='json')),time.time()))
        # Exposure recorded before payload leaves transaction. Lost HTTP responses stay charged.
        return ShareOutcome(state=state,event_id=event,payload=payload)

    def acknowledge(self,request,context):
        r=ShareRequest.model_validate(request);c=TrustedRecipientContext.model_validate(context)
        if (r.recipient_id,r.purpose)!=(c.recipient_id,c.purpose) or not self.authorize(r,c):raise PermissionError('CURRENT_CONSENT_REQUIRED')
        fp=hashlib.sha256(canonical(r.model_dump(mode='json')).encode()).hexdigest()
        with self.ledger.tx() as db:
            row=db.execute('SELECT * FROM patient_shares WHERE request_id=?',(r.request_id,)).fetchone()
            if row is None or row['fingerprint']!=fp:raise ValueError('SHARE_BINDING_MISMATCH')
            if row['state'] not in ('POTENTIALLY_EXPOSED','DELIVERED'):raise ValueError('NOT_RELEASED')
            db.execute("UPDATE patient_shares SET state='DELIVERED' WHERE request_id=?",(r.request_id,))
        return {'state':'DELIVERED','event_id':row['event_id']}
