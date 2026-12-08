"""Trusted offline evidence enrollment. Existing disclosure history is never reset."""
from contextlib import closing
import hashlib,os,sqlite3
from pathlib import Path
from .directory import PinnedDirectory
from .evidence import EvidenceAuthority,EvidenceCatalog,EvidenceError
from .migration import backup_deployment,check_registered
from ..deployment import open_deployment


def verify_evidence_registration(guard,catalog_pin,directory_pin):
    guard.assert_current()
    with closing(sqlite3.connect(f"{Path(guard.data['registry']).as_uri()}?mode=ro",uri=True)) as db:
        row=db.execute('SELECT catalog_pin,directory_pin FROM b2b2_evidence_authority WHERE singleton=1').fetchone()
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='b2b2_evidence_bindings'").fetchone()
    if row!=(catalog_pin,directory_pin) or not exists:raise EvidenceError('EVIDENCE_REGISTRATION_MISMATCH')


def register_evidence(config,deployment_pin,directory_path,directory_pin,catalog_path,catalog_pin,backup_path,*,previous_pin=None):
    guard=open_deployment(config,deployment_pin)
    try:
        directory=PinnedDirectory(directory_path,directory_pin);identity=check_registered(guard,directory)
        raw=Path(catalog_path).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=catalog_pin:raise EvidenceError('EVIDENCE_CATALOG_CHANGED')
        catalog=EvidenceCatalog.model_validate_json(raw)
        if (catalog.deployment_pin,catalog.directory_pin,catalog.policy_version)!=(deployment_pin,directory_pin,identity.policy_version):raise EvidenceError('EVIDENCE_PIN_MISMATCH')
        keys={(s.tenant_id,s.principal_id) for s in identity.subjects}
        if any((e.tenant_id,e.principal_id) not in keys for e in catalog.records):raise EvidenceError('EVIDENCE_SUBJECT_MISMATCH')
        evidence_backup=Path(str(backup_path)+'.evidence.json')
        if evidence_backup.exists():raise EvidenceError('BACKUP_ALREADY_EXISTS')
        backup_deployment(guard,directory,backup_path)
        with evidence_backup.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        path=Path(guard.data['registry'])
        with closing(sqlite3.connect(f'{path.as_uri()}?mode=rw',uri=True,isolation_level=None)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS b2b2_evidence_authority(singleton INTEGER PRIMARY KEY CHECK(singleton=1),catalog_pin TEXT NOT NULL,directory_pin TEXT NOT NULL,catalog_version INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS b2b2_evidence_bindings(evidence_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,subject TEXT NOT NULL,catalog_pin TEXT NOT NULL)')
            old=db.execute('SELECT catalog_pin,directory_pin,catalog_version FROM b2b2_evidence_authority WHERE singleton=1').fetchone()
            if old and (not previous_pin or old[0]!=previous_pin):raise EvidenceError('EVIDENCE_PREVIOUS_PIN_REQUIRED')
            if not old and previous_pin:raise EvidenceError('EVIDENCE_PREVIOUS_PIN_MISMATCH')
            if old and catalog.catalog_version<=old[2]:raise EvidenceError('EVIDENCE_VERSION_NOT_INCREASED')
            if old:db.execute('UPDATE b2b2_evidence_authority SET catalog_pin=?,directory_pin=?,catalog_version=? WHERE singleton=1',(catalog_pin,directory_pin,catalog.catalog_version))
            else:db.execute('INSERT INTO b2b2_evidence_authority VALUES(1,?,?,?)',(catalog_pin,directory_pin,catalog.catalog_version))
            db.commit()
        verify_evidence_registration(guard,catalog_pin,directory_pin)
    finally:guard.close()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Trusted offline evidence registration')
    p.add_argument('--deployment-config',required=True);p.add_argument('--directory',required=True);p.add_argument('--catalog',required=True);p.add_argument('--backup',required=True);p.add_argument('--previous-pin')
    a=p.parse_args();register_evidence(a.deployment_config,os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),a.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),a.catalog,os.environ.get('MEDSHIELD_EVIDENCE_PIN',''),a.backup,previous_pin=a.previous_pin)
    print('EVIDENCE_REGISTERED; previous bindings and ledger retained')
