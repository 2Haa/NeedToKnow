from pathlib import Path
import pytest
from medshield3.deployment import provision, open_deployment
from test_trusted import ROOT, SERVICE, APPROVE


def install(tmp_path):
    import sys
    sys.path.insert(0,str(ROOT))
    from hcpg import DisclosureLedger
    ledger=tmp_path/'ledger'/'events.sqlite3'
    instance=DisclosureLedger(ledger)
    config=tmp_path/'authority'/'deployment.json';registry=tmp_path/'authority'/'binding.json'
    digest=provision(config,ledger,registry,instance.ledger_id,tenant='tenant',principal='alice')
    return config,registry,ledger,instance.ledger_id,digest


def test_continuity_rejects_different_ledgers_registries_and_subject(tmp_path):
    config,registry,ledger,lid,digest=install(tmp_path)
    guard=open_deployment(config,digest)
    try:
        guard.assert_current(ledger=ledger,registry=registry,ledger_id=lid,tenant='tenant',principal='alice')
        for kw in ({'ledger':tmp_path/'other'/'events.sqlite3'},{'registry':tmp_path/'other'/'binding.json'},{'ledger_id':'wrong'},{'principal':'bob'}):
            with pytest.raises(Exception):guard.assert_current(**kw)
    finally:guard.close()


def test_registry_missing_restart_and_concurrent_start_fail_closed(tmp_path):
    config,registry,ledger,lid,digest=install(tmp_path)
    first=open_deployment(config,digest)
    try:
        with pytest.raises(Exception):open_deployment(config,digest)
        registry.unlink()
        with pytest.raises(Exception):first.assert_current()
    finally:first.close()
    with pytest.raises(Exception):open_deployment(config,digest)


def test_supported_service_counterexample_and_restart(tmp_path):
    from fastapi.testclient import TestClient
    from medshield3.trusted_server import create_deployed_app
    from test_b1_service import release
    config,registry,ledger,lid,digest=install(tmp_path)
    app=create_deployed_app(ROOT,config,digest,SERVICE,APPROVE,allowed_cases=('case-H01',))
    c=TestClient(app)
    group={'department':'内分泌科','visit_date':'2026-08-20'}
    assert release(c,{'statistic':'membership','entity_ref':'case-H01','cohort':group},'one','one')['status']=='RELEASED'
    with pytest.raises(Exception):create_deployed_app(ROOT,config,digest,SERVICE,APPROVE,allowed_cases=('case-H01',))
    app.state.deployment_guard.close()
    app2=create_deployed_app(ROOT,config,digest,SERVICE,APPROVE,allowed_cases=('case-H01',))
    try:
        c2=TestClient(app2)
        result=release(c2,{'statistic':'histogram','cohort':group},'two','two')
        assert result=={'status':'NOT_RELEASED','artifact':None}
        registry.unlink()
        tid=c2.post('/tasks',json={'session_id':'three'},headers={'X-Service-Token':SERVICE}).json()['task_id']
        from test_trusted import approve,execute
        p={'statistic':'count','field':'age','cohort':{}}
        assert approve(c2,tid,[p]).status_code==200
        assert execute(c2,tid,0,p,'three').status_code==503
    finally:app2.state.deployment_guard.close()


def test_modified_pinned_config_and_wrong_pin_fail(tmp_path):
    config,registry,ledger,lid,digest=install(tmp_path)
    with pytest.raises(Exception):open_deployment(config,'0'*64)
    text=config.read_text(encoding='utf-8').replace('alice','mallory')
    config.write_text(text,encoding='utf-8')
    with pytest.raises(Exception):open_deployment(config,digest)


def test_two_independent_directory_configs_cannot_run_together(tmp_path):
    first=install(tmp_path/'first');second=install(tmp_path/'second')
    guard=open_deployment(first[0],first[4])
    try:
        with pytest.raises(Exception,match='SINGLE_SERVICE_ALREADY_RUNNING'):
            open_deployment(second[0],second[4])
        with pytest.raises(Exception):open_deployment(second[0],first[4])
    finally:guard.close()


def test_ledger_rollback_is_detected_before_release(tmp_path):
    import sqlite3
    from fastapi.testclient import TestClient
    from medshield3.trusted_server import create_deployed_app
    from test_b1_service import release
    config,registry,ledger,lid,digest=install(tmp_path)
    backup=tmp_path/'old.sqlite'
    with sqlite3.connect(ledger) as source,sqlite3.connect(backup) as dest:source.backup(dest)
    app=create_deployed_app(ROOT,config,digest,SERVICE,APPROVE,allowed_cases=('case-H01',))
    c=TestClient(app)
    assert release(c,{'statistic':'fact','entity_ref':'case-H01','field':'department'},'s','k')['status']=='RELEASED'
    app.state.deployment_guard.close()
    with sqlite3.connect(backup) as source,sqlite3.connect(ledger) as dest:source.backup(dest)
    with pytest.raises(Exception,match='LEDGER_CHECKPOINT_MISMATCH'):
        create_deployed_app(ROOT,config,digest,SERVICE,APPROVE,allowed_cases=('case-H01',))


def test_cross_process_concurrent_launch_is_rejected(tmp_path):
    import subprocess,sys
    first=install(tmp_path/'first');second=install(tmp_path/'second')
    guard=open_deployment(first[0],first[4])
    try:
        code='from medshield3.deployment import open_deployment; import sys; open_deployment(sys.argv[1],sys.argv[2])'
        proc=subprocess.run([sys.executable,'-c',code,str(second[0]),second[4]],capture_output=True,text=True,timeout=20)
        assert proc.returncode!=0 and 'SINGLE_SERVICE_ALREADY_RUNNING' in proc.stderr
    finally:guard.close()


def test_legacy_in_process_factory_disabled_without_explicit_test_mode(tmp_path):
    import os,subprocess,sys
    env=os.environ.copy();env.pop('MEDSHIELD_UNSAFE_TEST_ONLY',None)
    code=('from medshield3.trusted_server import create_app; '
          'create_app(sys.argv[1],sys.argv[2],"s"*32,"a"*32,bootstrap=True)')
    proc=subprocess.run([sys.executable,'-c','import sys;'+code,str(ROOT),str(tmp_path/'unsafe.sqlite')],env=env,capture_output=True,text=True,timeout=20)
    assert proc.returncode!=0 and 'UNSAFE_LEGACY_ENTRY_DISABLED' in proc.stderr


def test_adopt_existing_ledger_requires_correct_authoritative_id(tmp_path):
    import subprocess,sys
    _,_,ledger,lid,_=install(tmp_path/'old')
    root=tmp_path/'migration'
    base=[sys.executable,'-m','medshield3.deployment','--hcpg-root',str(ROOT),'--config',str(root/'config.json'),
          '--ledger',str(ledger),'--registry',str(root/'bindings.sqlite'),'--tenant','tenant','--principal','alice','--adopt-existing-ledger']
    wrong=subprocess.run(base+['--expected-ledger-id','wrong'],capture_output=True,text=True,timeout=20)
    assert wrong.returncode!=0 and not (root/'config.json').exists()
    ok=subprocess.run(base+['--expected-ledger-id',lid],capture_output=True,text=True,timeout=20)
    assert ok.returncode==0 and 'MEDSHIELD_DEPLOYMENT_PIN=' in ok.stdout


def test_adoption_rejects_new_subject_with_existing_history(tmp_path):
    from fastapi.testclient import TestClient
    from medshield3.trusted_server import create_app
    from test_b1_service import release
    config,registry,ledger,lid,digest=install(tmp_path/'old')
    app=create_app(ROOT,ledger,SERVICE,APPROVE,tenant='tenant',principal='alice',expected_ledger_id=lid,registry_path=registry,allowed_cases=('case-H01',))
    assert release(TestClient(app),{'statistic':'fact','entity_ref':'case-H01','field':'department'},'s','k')['status']=='RELEASED'
    with pytest.raises(ValueError,match='SUBJECT_HISTORY_NOT_FOUND'):
        provision(tmp_path/'new'/'config',ledger,tmp_path/'new'/'registry',lid,tenant='tenant',principal='mallory')
