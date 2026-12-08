"""Actual subprocess HTTP acceptance; never TestClient or Qwen."""
import json,os,subprocess,sys,tempfile
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('group',('counts','business','failures','guards'))
def test_real_loopback_p0_integration(tmp_path,group):
    # Keep actual HTTP histories outside pytest's rotating temporary tree.
    base=Path(os.environ.get('P0_HTTP_REGRESSION_OUTPUT_ROOT',tempfile.gettempdir()))
    base.mkdir(parents=True,exist_ok=True)
    persistent=Path(tempfile.mkdtemp(prefix='MedShield-P0-HTTP-',dir=base))
    output=persistent/'private-http';log=persistent/'process-private.log'
    (tmp_path/'persistent-location.txt').write_text(str(persistent),encoding='utf-8')
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONIOENCODING':'utf-8'}
    with log.open('w',encoding='utf-8') as out:
        r=subprocess.run([sys.executable,'-m','experiments.p0_http','--output',str(output),'--group',group],cwd=ROOT,env=env,stdout=out,stderr=subprocess.STDOUT,timeout=180)
    assert r.returncode==0,log.read_text(encoding='utf-8')[-5000:]
    result=json.loads((output/'summary.json').read_bytes())
    assert result['execution']=='REAL_LOCAL_HTTP' and result['status']=='COMPLETE'
    assert result['qwen_calls']==0 and result['holdout'] is False
    if group=='counts':
        assert all(not result['counts'][who]['oracle']['recoverable'] for who in ('A','B','C'))
        assert result['counts']['old_original_counterexample']['oracle']['recoverable']
    elif group=='business':
        assert result[group]['unverifiable']==0 and result[group]['generalize']['new_task']
    elif group=='failures':
        assert all(v.get('new_disclosures',0)==0 for v in result[group].values())
    else:
        assert result[group]['cached_old_core']=='REFUSED'
        assert result[group]['experiments_namespace']=='AGENT_ORACLE_PRESERVED'
