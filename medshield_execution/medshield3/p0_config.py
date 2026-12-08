"""Pinned host-only P0 integration. No request-supplied configuration or fallback."""
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

AGENT = Path(__file__).resolve().parents[1]
LOCK = AGENT/'verification/P0_CORE_LOCK.json'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(root,*args):
    return subprocess.check_output(['git','-c','safe.directory='+root.as_posix(),'-C',str(root),*args],text=True,stderr=subprocess.DEVNULL).strip()


class P0Config(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,strict=True)
    version:Literal['P0_HTTP_DEPLOYMENT_v1']
    enabled:Literal[True]
    core_root:str
    core_commit:str
    core_lock_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    fixtures_root:str
    expected_snapshots:dict[str,str]
    ledger_id:str
    ledger_path:str
    public_count_catalog:str
    public_count_pin:str=Field(pattern=r'^[0-9a-f]{64}$')
    global_datasets:tuple[str,...]
    authority_root:str
    authority_id:str
    startup_attestation:str


class P0Deployment:
    def __init__(self,path,pin,core_root):
        self.path=Path(path).resolve();self.pin=pin
        if not pin or sha(self.path)!=pin:raise ValueError('P0_CONFIG_PIN_MISMATCH')
        self.config=P0Config.model_validate_json(self.path.read_bytes());c=self.config
        self.root=Path(core_root).resolve()
        if self.root!=Path(c.core_root).resolve():raise ValueError('P0_CORE_PATH_MISMATCH')
        lock=json.loads(LOCK.read_bytes())
        if sha(LOCK)!=c.core_lock_sha256 or lock['version']!='P0_CORE_LOCK_v1' or c.core_commit!=lock['commit'] or git(self.root,'rev-parse','HEAD')!=lock['commit']:
            raise ValueError('P0_CORE_VERSION_MISMATCH')
        files={p.relative_to(self.root).as_posix():sha(p) for p in (self.root/'hcpg').rglob('*.py')}
        if files!=lock['files']:raise ValueError('P0_CORE_SOURCE_MISMATCH')
        common=Path(git(self.root,'rev-parse','--git-common-dir'))
        if not common.is_absolute():common=self.root/common
        self.repositories=(AGENT,self.root,common.resolve().parent)
        for p in (self.path,c.fixtures_root,c.ledger_path,c.public_count_catalog,c.authority_root,c.startup_attestation):self.require_external(p)
        self.assert_current()
        # Load the package by explicit file location, never prepend the core's
        # top-level experiments package to sys.path. A cached wrong core is fatal.
        self.verify_loaded()
        if 'hcpg' not in sys.modules:
            spec=importlib.util.spec_from_file_location('hcpg',self.root/'hcpg/__init__.py',submodule_search_locations=[str(self.root/'hcpg')])
            module=importlib.util.module_from_spec(spec);sys.modules['hcpg']=module
            try:spec.loader.exec_module(module)
            except BaseException:
                for name in list(sys.modules):
                    if name=='hcpg' or name.startswith('hcpg.'):sys.modules.pop(name,None)
                raise
        self.verify_loaded()
        self.lock=lock

    def require_external(self,path):
        path=Path(path).resolve()
        if any(path==r or r in path.parents for r in self.repositories):raise ValueError('P0_PRIVATE_PATH_INSIDE_REPOSITORY')

    def verify_loaded(self):
        for name,module in list(sys.modules.items()):
            if name=='hcpg' or name.startswith('hcpg.'):
                path=Path(getattr(module,'__file__','')).resolve()
                if self.root/'hcpg' not in path.parents:raise ValueError('P0_CACHED_CORE_MISMATCH')

    def assert_current(self):
        c=self.config
        if sha(self.path)!=self.pin or sha(c.public_count_catalog)!=c.public_count_pin:raise ValueError('P0_CONFIGURATION_CHANGED')
        from_types=json.loads((Path(c.authority_root)/'authority.json').read_bytes())
        if from_types!={'version':'PUBLIC_COUNT_AUTHORITY_v1','id':c.authority_id}:raise ValueError('P0_AUTHORITY_MISMATCH')
        if not (Path(c.authority_root)/(c.ledger_id+'.state')).is_file():raise ValueError('P0_CONTINUITY_REQUIRED')

    def initialize(self,guard):
        c=self.config
        for path in (guard.config,guard.data['ledger'],guard.data['registry'],guard.data['lock']):self.require_external(path)
        if c.ledger_id!=guard.data['ledger_id'] or Path(c.ledger_path).resolve()!=Path(guard.data['ledger']).resolve():raise ValueError('P0_LEDGER_MISMATCH')
        from hcpg import TrustedData,DisclosureLedger,HCPG
        from hcpg.public_counts import load_public_counts
        data=TrustedData(c.fixtures_root)
        if data.snapshots!=c.expected_snapshots:raise ValueError('P0_SNAPSHOT_MISMATCH')
        public=load_public_counts(data,c.public_count_catalog,c.public_count_pin)
        if public.descriptor['version']!='PUBLIC_COUNT_SCOPE_v2' or tuple(sorted(public._required_globals))!=tuple(sorted(c.global_datasets)) or public._authority!=(Path(c.authority_root).resolve(),c.authority_id):raise ValueError('P0_PUBLIC_SCOPE_MISMATCH')
        ledger=DisclosureLedger(c.ledger_path,expected_id=c.ledger_id)
        core=HCPG(data,ledger,public_counts=public)
        self.verify_loaded()
        attestation={'version':'P0_STARTUP_ATTESTATION_v1','core_commit':c.core_commit,'core_root':str(self.root),
                     'loaded_hcpg':str(Path(sys.modules['hcpg'].__file__).resolve()),'core_lock_sha256':c.core_lock_sha256,
                     'source_sha256':self.lock['files'],'p0_config_sha256':self.pin,'public_catalog_sha256':c.public_count_pin,
                     'snapshots':data.snapshots,'ledger_id':ledger.ledger_id,'knowledge_scope':list(c.global_datasets),'continuity':'VERIFIED'}
        # A separate attestation per launch preserves restart diagnostics.
        import uuid
        path=Path(c.startup_attestation);path.mkdir(parents=True,exist_ok=True)
        with (path/(uuid.uuid4().hex+'.json')).open('x',encoding='utf-8') as out:json.dump(attestation,out,ensure_ascii=False,indent=2)
        return data,ledger,core
