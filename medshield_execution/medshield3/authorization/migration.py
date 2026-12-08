"""Offline trusted-host registration of a pinned identity directory in B1.1 continuity state."""
from contextlib import closing
import hashlib,json,os,sqlite3
from pathlib import Path
from .directory import PinnedDirectory
from ..deployment import open_deployment


def subject_key(subject):
    return json.dumps([subject.tenant_id,subject.principal_id],separators=(',',':'))

def check_registered(guard,directory):
    guard.assert_current();data=directory.read();d=guard.data
    if any(s.tenant_id!=d['tenant'] for s in data.subjects):raise ValueError('TENANT_OUTSIDE_DEPLOYMENT')
    if (d['tenant'],d['principal']) not in {(s.tenant_id,s.principal_id) for s in data.subjects}:raise ValueError('ANCHOR_SUBJECT_MISSING')
    with closing(sqlite3.connect(f"{Path(d['registry']).as_uri()}?mode=ro",uri=True)) as db:
        row=db.execute('SELECT directory_pin,ledger_id FROM b2a_authority WHERE singleton=1').fetchone()
        if row!=(directory.pin,d['ledger_id']):raise ValueError('DIRECTORY_BINDING_MISMATCH')
        for s in data.subjects:
            digest=hashlib.sha256(subject_key(s).encode()).hexdigest()
            if db.execute('SELECT ledger_id FROM bindings WHERE subject_hash=?',(digest,)).fetchone()!=(d['ledger_id'],):raise ValueError('SUBJECT_LEDGER_MISMATCH')
    return data

def backup_deployment(guard,directory,backup_path,new_directory=None):
    d=guard.data
    backup=Path(backup_path).resolve();backup.parent.mkdir(parents=True,exist_ok=True)
    ledger_backup=Path(str(backup)+'.ledger.sqlite')
    config_backup=Path(str(backup)+'.deployment.json')
    anchor_backup=Path(str(backup)+'.ledger.anchor')
    directory_backup=Path(str(backup)+'.directory.json')
    new_backup=Path(str(backup)+'.new-directory.json') if new_directory is not None else None
    backup_paths=(backup,ledger_backup,config_backup,anchor_backup,directory_backup)+((new_backup,) if new_backup else ())
    if any(path.exists() for path in backup_paths):raise ValueError('BACKUP_ALREADY_EXISTS')
    def reserve(path):
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    def snapshot(source_path,destination):
        reserve(destination)
        with closing(sqlite3.connect(f'{Path(source_path).as_uri()}?mode=ro',uri=True)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()!=('ok',):raise ValueError('BACKUP_INVALID')
    def backup_bytes(destination,content):
        with destination.open('xb') as f:f.write(content);f.flush();os.fsync(f.fileno())
    snapshot(d['registry'],backup)
    snapshot(d['ledger'],ledger_backup)
    backup_bytes(config_backup,guard.config.read_bytes())
    backup_bytes(anchor_backup,Path(str(d['ledger'])+'.anchor').read_bytes())
    backup_bytes(directory_backup,directory.path.read_bytes())
    if new_backup:backup_bytes(new_backup,new_directory.path.read_bytes())


def register_directory(config,deployment_pin,directory_path,directory_pin,backup_path):
    """Trusted offline provisioning; exclusively creates a backup, never clears ledger history."""
    directory=PinnedDirectory(directory_path,directory_pin);subjects=directory.read().subjects
    guard=open_deployment(config,deployment_pin)
    try:
        d=guard.data
        if any(s.tenant_id!=d['tenant'] for s in subjects):raise ValueError('TENANT_OUTSIDE_DEPLOYMENT')
        if (d['tenant'],d['principal']) not in {(s.tenant_id,s.principal_id) for s in subjects}:raise ValueError('ANCHOR_SUBJECT_MISSING')
        known={subject_key(s) for s in subjects}
        with closing(sqlite3.connect(f"{Path(d['ledger']).as_uri()}?mode=ro",uri=True)) as ledger:
            if not {r[0] for r in ledger.execute('SELECT DISTINCT subject FROM events')} <= known:raise ValueError('HISTORICAL_SUBJECT_MISSING')
        backup_deployment(guard,directory,backup_path)
        with closing(sqlite3.connect(f"{Path(d['registry']).as_uri()}?mode=rw",uri=True,isolation_level=None)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS b2a_authority(singleton INTEGER PRIMARY KEY CHECK(singleton=1),directory_pin TEXT NOT NULL,ledger_id TEXT NOT NULL)')
            old=db.execute('SELECT directory_pin,ledger_id FROM b2a_authority WHERE singleton=1').fetchone()
            if old and old!=(directory_pin,d['ledger_id']):raise ValueError('DIRECTORY_ALREADY_BOUND')
            for s in subjects:
                key=hashlib.sha256(subject_key(s).encode()).hexdigest()
                existing=db.execute('SELECT ledger_id FROM bindings WHERE subject_hash=?',(key,)).fetchone()
                if existing and existing[0]!=d['ledger_id']:raise ValueError('SUBJECT_LEDGER_MISMATCH')
                db.execute('INSERT OR IGNORE INTO bindings VALUES(?,?)',(key,d['ledger_id']))
            db.execute('INSERT OR IGNORE INTO b2a_authority VALUES(1,?,?)',(directory_pin,d['ledger_id']))
            db.commit()
        check_registered(guard,directory)
    finally:guard.close()


def update_directory(config,deployment_pin,old_path,old_pin,new_path,new_pin,backup_path):
    """Trusted offline revision; stable principal keys preserve the same ledger history."""
    old= PinnedDirectory(old_path,old_pin);new= PinnedDirectory(new_path,new_pin)
    guard=open_deployment(config,deployment_pin)
    try:
        old_data=check_registered(guard,old);new_data=new.read();d=guard.data
        if new_data.policy_version.revocation_version<=old_data.policy_version.revocation_version:raise ValueError('REVOCATION_VERSION_NOT_INCREASED')
        old_subjects={subject_key(x):x for x in old_data.subjects};new_subjects={subject_key(x):x for x in new_data.subjects}
        if not old_subjects.keys()<=new_subjects.keys():raise ValueError('EXISTING_SUBJECT_REMOVAL_FORBIDDEN')
        if any(x.tenant_id!=d['tenant'] for x in new_data.subjects):raise ValueError('TENANT_OUTSIDE_DEPLOYMENT')
        previous_credentials={x.credential_sha256:subject_key(x) for x in old_data.subjects}
        if any(x.credential_sha256 in previous_credentials and previous_credentials[x.credential_sha256]!=subject_key(x) for x in new_data.subjects):raise ValueError('CREDENTIAL_REASSIGNMENT_FORBIDDEN')
        backup_deployment(guard,old,backup_path,new_directory=new)
        old.read();new.read();guard.assert_current()
        with closing(sqlite3.connect(f"{Path(d['registry']).as_uri()}?mode=rw",uri=True,isolation_level=None)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT directory_pin,ledger_id FROM b2a_authority WHERE singleton=1').fetchone()!=(old_pin,d['ledger_id']):raise ValueError('DIRECTORY_BINDING_MISMATCH')
            for subject in new_data.subjects:
                key=hashlib.sha256(subject_key(subject).encode()).hexdigest()
                found=db.execute('SELECT ledger_id FROM bindings WHERE subject_hash=?',(key,)).fetchone()
                if found and found[0]!=d['ledger_id']:raise ValueError('SUBJECT_LEDGER_MISMATCH')
                db.execute('INSERT OR IGNORE INTO bindings VALUES(?,?)',(key,d['ledger_id']))
            db.execute('UPDATE b2a_authority SET directory_pin=? WHERE singleton=1',(new_pin,));db.commit()
        check_registered(guard,new)
    finally:guard.close()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Trusted offline administrator only')
    p.add_argument('--deployment-config',required=True);p.add_argument('--directory',required=True);p.add_argument('--backup',required=True);p.add_argument('--previous-directory')
    args=p.parse_args()
    if args.previous_directory:
        update_directory(args.deployment_config,os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),args.previous_directory,os.environ.get('MEDSHIELD_PREVIOUS_DIRECTORY_PIN',''),args.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),args.backup)
    else:
        register_directory(args.deployment_config,os.environ.get('MEDSHIELD_DEPLOYMENT_PIN',''),args.directory,os.environ.get('MEDSHIELD_DIRECTORY_PIN',''),args.backup)
    print('DIRECTORY_REGISTERED; existing disclosure history retained')
