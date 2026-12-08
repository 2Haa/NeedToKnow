"""Offline trusted review-store enrollment. Never reset protected history."""
from contextlib import closing
import hashlib,hmac,os,sqlite3
from pathlib import Path
from .directory import PinnedDirectory
from .migration import backup_deployment,check_registered
from .evidence_migration import verify_evidence_registration
from ..deployment import open_deployment


def key_bytes(secret):
    if not isinstance(secret,str) or len(secret.encode('utf-8'))<32:raise ValueError('REVIEW_SECRET_REQUIRED')
    return hmac.new(secret.encode('utf-8'),b'medshield-b2b2-review-v1',hashlib.sha256).digest()

def verify_review_registration(guard,secret):
    guard.assert_current();key=key_bytes(secret);kid=hashlib.sha256(key).hexdigest()
    path=Path(guard.data['registry'])
    with closing(sqlite3.connect(f'{path.as_uri()}?mode=ro',uri=True)) as db:
        row=db.execute('SELECT key_id FROM b2b2_review_authority WHERE singleton=1').fetchone()
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone()
    if row!=(kid,) or not exists:raise ValueError('REVIEW_REGISTRATION_MISMATCH')
    return key

def register_review(config,pin,directory_path,directory_pin,evidence_pin,secret,backup_path):
    key=key_bytes(secret);guard=open_deployment(config,pin)
    try:
        directory=PinnedDirectory(directory_path,directory_pin);identity=check_registered(guard,directory)
        verify_evidence_registration(guard,evidence_pin,directory_pin)
        if any(hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(),s.credential_sha256) for s in identity.subjects):raise ValueError('REVIEW_SECRET_MUST_BE_DISTINCT')
        backup_deployment(guard,directory,backup_path)
        path=Path(guard.data['registry'])
        with closing(sqlite3.connect(f'{path.as_uri()}?mode=rw',uri=True,isolation_level=None)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS b2b2_review_authority(singleton INTEGER PRIMARY KEY CHECK(singleton=1),key_id TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, body TEXT NOT NULL, mac TEXT NOT NULL)')
            kid=hashlib.sha256(key).hexdigest();old=db.execute('SELECT key_id FROM b2b2_review_authority WHERE singleton=1').fetchone()
            if old and old!=(kid,):raise ValueError('REVIEW_KEY_MISMATCH')
            db.execute('INSERT OR IGNORE INTO b2b2_review_authority VALUES(1,?)',(kid,));db.commit()
        verify_review_registration(guard,secret)
    finally:guard.close()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Trusted offline reviewer store registration')
    p.add_argument('--deployment-config',required=True);p.add_argument('--directory',required=True);p.add_argument('--backup',required=True)
    a=p.parse_args();register_review(a.deployment_config,os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),a.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),os.environ.get('MEDSHIELD_EVIDENCE_PIN',''),os.environ.get('MEDSHIELD_REVIEW_SECRET',''),a.backup)
    print('REVIEW_REGISTERED; existing ledger and bindings retained')
