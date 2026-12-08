"""Host-owned continuity state, kept OUTSIDE ledger backup/restore directories.

The host must protect this directory and its fixed authority ID separately from
SQLite backups. Restoring both trust authority and database is outside this local
rollback model. Crashes between anchor advance and SQLite commit fail closed.
"""
from pathlib import Path
import hashlib,json,os,uuid
from .trusted import BoundaryError,canonical

AUTHORITY_VERSION='PUBLIC_COUNT_AUTHORITY_v1'

def provision_public_count_authority(root):
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True);path=root/'authority.json'
    if path.exists():
        try:
            r=json.loads(path.read_text(encoding='utf-8'))
            if r['version']!=AUTHORITY_VERSION or not r['id']:raise ValueError()
            return r['id']
        except (OSError,ValueError,KeyError):raise BoundaryError('PUBLIC_AUTHORITY_UNAVAILABLE') from None
    if any(root.glob('*.state')):raise BoundaryError('PUBLIC_AUTHORITY_MISSING')
    identifier=uuid.uuid4().hex
    try:
        with path.open('x',encoding='utf-8') as f:f.write(canonical({'version':AUTHORITY_VERSION,'id':identifier}));f.flush();os.fsync(f.fileno())
    except FileExistsError:return provision_public_count_authority(root)
    return identifier

def check_authority(root,identifier):
    try:
        r=json.loads((Path(root)/'authority.json').read_text(encoding='utf-8'))
        if r['version']!=AUTHORITY_VERSION or not identifier or r['id']!=identifier:raise ValueError()
    except (OSError,ValueError,KeyError,TypeError):raise BoundaryError('PUBLIC_AUTHORITY_UNAVAILABLE') from None

class PublicCountContinuity:
    def __init__(self,ledger,registry):
        root,identifier=registry._authority;root=Path(root).resolve();parent=ledger.path.resolve().parent
        if registry._ledger_binding!=(ledger.ledger_id,ledger.path.resolve()):raise BoundaryError('PUBLIC_LEDGER_BINDING_MISMATCH')
        if root==parent or parent in root.parents:raise BoundaryError('PUBLIC_AUTHORITY_MUST_BE_OUTSIDE_LEDGER_DIRECTORY')
        check_authority(root,identifier)
        self.root=root;self.identifier=identifier;self.ledger_id=ledger.ledger_id;self.descriptor=registry.descriptor
        self.path=root/(ledger.ledger_id+'.state')
    def stamp(self,db):
        payload={'policy':db.execute("SELECT value FROM meta WHERE key='policy'").fetchone()[0],
            'marker':db.execute("SELECT value FROM meta WHERE key='public_count_policy_v1'").fetchone()[0],
            'events':[dict(r) for r in db.execute('SELECT * FROM events ORDER BY id')],
            'transitions':[dict(r) for r in db.execute('SELECT * FROM transitions ORDER BY seq')]}
        return hashlib.sha256(canonical(payload).encode()).hexdigest()
    def _state(self,db):return {'version':'PUBLIC_COUNT_CONTINUITY_v1','authority_id':self.identifier,'ledger_id':self.ledger_id,'public_counts':self.descriptor,'state_sha256':self.stamp(db)}
    def _read(self):
        check_authority(self.root,self.identifier)
        try:return json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError,ValueError):raise BoundaryError('PUBLIC_CONTINUITY_UNAVAILABLE') from None
    def verify(self,db):
        try:
            if self._read()!=self._state(db):raise BoundaryError('PUBLIC_CONTINUITY_MISMATCH')
        except (TypeError,KeyError):raise BoundaryError('PUBLIC_CONTINUITY_MISMATCH') from None
    def initialize(self,db):
        check_authority(self.root,self.identifier)
        try:
            with self.path.open('x',encoding='utf-8') as f:f.write(canonical(self._state(db)));f.flush();os.fsync(f.fileno())
        except FileExistsError:raise BoundaryError('PUBLIC_CONTINUITY_ALREADY_EXISTS') from None
    def advance(self,db):
        state=self._state(db);old=self._read()
        if old.get('authority_id')!=self.identifier or old.get('ledger_id')!=self.ledger_id or old.get('public_counts')!=self.descriptor:raise BoundaryError('PUBLIC_CONTINUITY_MISMATCH')
        if state==old:return
        pending=self.root/(uuid.uuid4().hex+'.pending')
        with pending.open('x',encoding='utf-8') as f:f.write(canonical(state));f.flush();os.fsync(f.fileno())
        os.replace(pending,self.path)
