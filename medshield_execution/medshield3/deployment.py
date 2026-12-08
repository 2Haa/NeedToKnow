"""Single-host deployment continuity. Configuration and pin require OS protection."""
from contextlib import closing
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')


def _exclusive(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())


def provision(config,ledger,registry,ledger_id,*,tenant,principal):
    """One-time trusted-admin operation; preserve the returned pin externally."""
    config,ledger,registry=map(lambda x:Path(x).resolve(),(config,ledger,registry))
    lock=Path(str(registry)+'.lock')
    if any(x.exists() for x in (config,registry,lock)):raise ValueError('ALREADY_PROVISIONED')
    if not ledger.is_file() or not Path(str(ledger)+'.anchor').is_file():raise ValueError('LEDGER_MISSING')
    if Path(str(ledger)+'.anchor').read_text(encoding='ascii').strip()!=ledger_id:raise ValueError('LEDGER_ID_MISMATCH')
    with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
        if db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()!=(ledger_id,):raise ValueError('LEDGER_ID_MISMATCH')
    if not tenant or not principal:raise ValueError('SUBJECT_REQUIRED')
    subject=json.dumps([tenant,principal],separators=(',',':'))
    with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
        subjects={row[0] for row in db.execute('SELECT DISTINCT subject FROM events')}
    if subjects and subject not in subjects:raise ValueError('SUBJECT_HISTORY_NOT_FOUND')
    token=uuid.uuid4().hex
    registry.parent.mkdir(parents=True,exist_ok=True)
    # O_EXCL prevents accidental replacement. A failed provision is not auto-repaired.
    fd=os.open(registry,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    with closing(sqlite3.connect(registry)) as db:
        db.execute('CREATE TABLE metadata(registry_id TEXT NOT NULL, checkpoint INTEGER NOT NULL)')
        with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as ldb:
            checkpoint=ldb.execute('SELECT COALESCE(MAX(seq),0) FROM transitions').fetchone()[0]
        db.execute('INSERT INTO metadata VALUES(?,?)',(token,checkpoint))
        db.execute('CREATE TABLE bindings(subject_hash TEXT PRIMARY KEY,ledger_id TEXT NOT NULL)')
        subject=json.dumps([tenant,principal],separators=(',',':'))
        db.execute('INSERT INTO bindings VALUES(?,?)',(hashlib.sha256(subject.encode()).hexdigest(),ledger_id))
        db.commit()
    _exclusive(lock,token.encode('ascii'))
    data={'version':1,'mode':'single-service','ledger':str(ledger),'ledger_id':ledger_id,
          'registry':str(registry),'registry_id':token,'lock':str(lock),'tenant':tenant,'principal':principal}
    raw=_canonical(data);_exclusive(config,raw)
    return hashlib.sha256(raw).hexdigest()


class DeploymentGuard:
    def __init__(self,config,pin):
        self.config=Path(config).resolve();self.pin=pin;self.handle=None;self.global_handle=None
        if not pin or len(pin)!=64:raise ValueError('DEPLOYMENT_PIN_REQUIRED')
        self.data=json.loads(self.config.read_bytes())
        if self.data.get('version')!=1 or self.data.get('mode')!='single-service':raise ValueError('UNSUPPORTED_DEPLOYMENT')
        self.assert_current()
        self._acquire_host_singleton()
        try:
            self.handle=open(self.data['lock'],'r+b')
            if os.name=='nt':
                import msvcrt
                self.handle.seek(32)
                msvcrt.locking(self.handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assert_current()
        except BaseException:
            self.close();raise ValueError('DEPLOYMENT_LOCK_UNAVAILABLE')

    def _acquire_host_singleton(self):
        # The demo supports one trusted service per Windows host/session, even
        # when a second launch points at a different directory or registry.
        if os.name=='nt':
            import ctypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.CreateSemaphoreW.argtypes=[ctypes.c_void_p,ctypes.c_long,ctypes.c_long,ctypes.c_wchar_p]
            kernel.CreateSemaphoreW.restype=ctypes.c_void_p
            handle=kernel.CreateSemaphoreW(None,1,1,'Global\\MedShieldHCPG-B11-SingleService')
            if not handle:raise OSError(ctypes.get_last_error(),'GLOBAL_SEMAPHORE_UNAVAILABLE')
            kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
            if kernel.WaitForSingleObject(handle,0)!=0:
                kernel.CloseHandle(ctypes.c_void_p(handle));raise ValueError('SINGLE_SERVICE_ALREADY_RUNNING')
            self.global_handle=handle
        else:
            raise ValueError('SUPPORTED_SINGLE_SERVICE_REQUIRES_WINDOWS')

    def assert_current(self,**expected):
        if hashlib.sha256(self.config.read_bytes()).hexdigest()!=self.pin:raise ValueError('DEPLOYMENT_PIN_MISMATCH')
        d=self.data
        for key,value in expected.items():
            if key in ('ledger','registry'):value=str(Path(value).resolve())
            if d.get(key)!=value:raise ValueError('DEPLOYMENT_MISMATCH')
        with open(d['lock'],'rb',buffering=0) as lock_file:
            if lock_file.read(32).decode('ascii')!=d['registry_id']:raise ValueError('DEPLOYMENT_LOCK_MISMATCH')
        if not Path(d['registry']).is_file():raise ValueError('REGISTRY_MISSING')
        with closing(sqlite3.connect(f"{Path(d['registry']).as_uri()}?mode=ro",uri=True)) as db:
            subject=json.dumps([d['tenant'],d['principal']],separators=(',',':'))
            h=hashlib.sha256(subject.encode()).hexdigest()
            meta=db.execute('SELECT registry_id,checkpoint FROM metadata').fetchall()
            if len(meta)!=1 or meta[0][0]!=d['registry_id']:raise ValueError('REGISTRY_MISMATCH')
            checkpoint=meta[0][1]
            if db.execute('SELECT ledger_id FROM bindings WHERE subject_hash=?',(h,)).fetchone()!=(d['ledger_id'],):raise ValueError('SUBJECT_LEDGER_MISMATCH')
        ledger=Path(d['ledger'])
        if not ledger.is_file() or Path(str(ledger)+'.anchor').read_text(encoding='ascii').strip()!=d['ledger_id']:raise ValueError('LEDGER_MISSING')
        with closing(sqlite3.connect(f'{ledger.as_uri()}?mode=ro',uri=True)) as db:
            if db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()!=(d['ledger_id'],):raise ValueError('LEDGER_ID_MISMATCH')
            if db.execute('SELECT COALESCE(MAX(seq),0) FROM transitions').fetchone()[0]!=checkpoint:raise ValueError('LEDGER_CHECKPOINT_MISMATCH')

    def advance(self):
        d=self.data
        with closing(sqlite3.connect(f"{Path(d['ledger']).as_uri()}?mode=ro",uri=True)) as db:
            current=db.execute('SELECT COALESCE(MAX(seq),0) FROM transitions').fetchone()[0]
        with closing(sqlite3.connect(f"{Path(d['registry']).as_uri()}?mode=rw",uri=True)) as db:
            row=db.execute('SELECT registry_id,checkpoint FROM metadata').fetchone()
            if not row or row[0]!=d['registry_id'] or current<row[1]:raise ValueError('LEDGER_CHECKPOINT_MISMATCH')
            db.execute('UPDATE metadata SET checkpoint=?',(current,));db.commit()
        self.assert_current()

    def close(self):
        if self.handle:
            self.handle.close();self.handle=None
        if self.global_handle:
            import ctypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.ReleaseSemaphore(ctypes.c_void_p(self.global_handle),1,None)
            kernel.CloseHandle(ctypes.c_void_p(self.global_handle));self.global_handle=None


def open_deployment(config,pin):return DeploymentGuard(config,pin)


def main():
    p=argparse.ArgumentParser(description='Trusted administrator: provision a new demo deployment')
    p.add_argument('--hcpg-root',required=True);p.add_argument('--config',required=True);p.add_argument('--ledger',required=True);p.add_argument('--registry',required=True)
    p.add_argument('--tenant',required=True);p.add_argument('--principal',required=True)
    p.add_argument('--adopt-existing-ledger',action='store_true');p.add_argument('--expected-ledger-id')
    a=p.parse_args();sys.path.insert(0,a.hcpg_root)
    from hcpg import DisclosureLedger
    ledger=Path(a.ledger)
    if a.adopt_existing_ledger:
        if not a.expected_ledger_id:raise ValueError('LEDGER_ID_REQUIRED')
        obj=DisclosureLedger(ledger,expected_id=a.expected_ledger_id)
    else:
        if a.expected_ledger_id or ledger.exists() or Path(str(ledger)+'.anchor').exists():raise ValueError('NEW_LEDGER_REQUIRED')
        obj=DisclosureLedger(ledger)
    pin=provision(a.config,ledger,a.registry,obj.ledger_id,tenant=a.tenant,principal=a.principal)
    print('MEDSHIELD_DEPLOYMENT_PIN='+pin,flush=True)
    print('HCPG_LEDGER_ID='+obj.ledger_id,flush=True)

if __name__=='__main__':main()

