"""Trusted presenter provisioning/launcher, separate from ordinary HTTP UI.

No safety algorithms are changed. Secrets and runtime material live outside Git.
Only processes created here are stopped; occupied ports/locks are never killed.
"""
import argparse,hashlib,json,os,runpy,socket,subprocess,sys,time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CORE=Path(r'D:\Codex\Workspace\2026-11-01\hcpg-core-v0-1-python-medshield\outputs\HCPG-PublicCount-Research')

def write(path,data):Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def port_free(port):
    with socket.socket() as s:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:s.bind(('127.0.0.1',port))
        except OSError:raise RuntimeError(f'LOCAL_PORT_{port}_IN_USE_REFUSE_START') from None

def prepare(output,core=CORE):
    from experiments.p0_http import Lab
    from medshield3.authorization.migration import update_directory
    from medshield3.authorization.models import IdentityDirectory
    output=Path(output).resolve()
    if output.exists():raise ValueError('OUTPUT_EXISTS_PRESERVE_HISTORY')
    for p in (8765,8501,8502):port_free(p)
    lab=Lab(output/'backend',Path(core).resolve())
    # Explicit trusted demo policy adds independent mean review within existing
    # researcher grants; it never increases maximum role or patient scope.
    old=lab.directory;oldpin=lab.dpin;doc=json.loads(old.read_bytes());doc['policy_version']['revocation_version']+=1
    for subject in doc['subjects']:
        subject['policy_version']=dict(doc['policy_version'])
        if subject['principal_id']=='alice':
            for grant in subject['grants']:
                if grant['template']=='research_stats':grant['review_operations']=['mean']
    path=lab.path/'identities-ui-v2.json';path.write_bytes(IdentityDirectory.model_validate(doc).model_dump_json().encode())
    update_directory(lab.config,lab.pin,old,oldpin,path,sha(path),lab.path/'ui-policy-backup')
    lab.directory=path;lab.dpin=sha(path);lab.make_evidence(2);lab.save_host()
    client_dir=output/'clients';client_dir.mkdir()
    personas=(('workspace','alice','科研演示 A','科研与隐私实验账号','科研统计 / 隐私评估','workspace'),('researcher','researcher','科研演示 B','普通科研账号','科研统计','workspace'),('reviewer','privacy-reviewer','独立 Reviewer','独立复核账号','独立审批','reviewer'),('doctor','doctor','医生演示','授权诊疗账号','合成病例诊疗','workspace'),('auditor','auditor','审计演示','审计演示账号','固定审计状态','workspace'))
    for filename,principal,name,role,purpose,mode in personas:
        cfg={'version':'MEDSHIELD_FRONTEND_v1','synthetic_only':True,'mode':mode,'base_url':'http://127.0.0.1:8765','display_name':name,'role_label':role,'purpose_label':purpose,'deployment_label':'P0 合成展示部署 · '+lab.ledger_id[:8],'credential':lab.credentials[principal],'history_path':str(output/'client-state'/(filename+'.json'))}
        if mode!='reviewer':cfg['approval_token']=lab.approval
        write(client_dir/(filename+'.json'),cfg)
    env={'MEDSHIELD_DEPLOYMENT_PIN':lab.pin,'MEDSHIELD_DIRECTORY_PIN':lab.dpin,'MEDSHIELD_EVIDENCE_PIN':lab.epin,'MEDSHIELD_APPROVAL_TOKEN':lab.approval,'MEDSHIELD_REVIEW_SECRET':lab.review_secret,'MEDSHIELD_P0_PIN':lab.ppin,'MEDSHIELD_P0_REQUIRED':'1'}
    args=['--hcpg-root',str(lab.root),'--deployment-config',str(lab.config),'--directory',str(lab.directory),'--evidence-catalog',str(lab.evidence),'--p0-config',str(lab.p0)]
    write(output/'launch-private.json',{'version':'COMPETITION_HOST_v1','core_root':str(lab.root),'args':args,'environment':env,'clients':str(client_dir),'tenant':lab.tenant,'synthetic_only':True})
    print('Synthetic deployment prepared: '+str(output),flush=True)

def run(output,no_ui=False,ui_entry='app.py',frontend_python=None):
    output=Path(output).resolve();cfg=json.loads((output/'launch-private.json').read_bytes())
    if ui_entry not in ('app.py','v2_app.py','v3_app.py'):raise ValueError('UNKNOWN_UI_ENTRYPOINT')
    if cfg['version']!='COMPETITION_HOST_v1' or cfg['synthetic_only'] is not True:raise ValueError('SYNTHETIC_CONFIGURATION_REQUIRED')
    for p in ((8765,) if no_ui else (8765,8501,8502)):port_free(p)
    processes=[];handles=[];ui_stops=[];launch_id=str(time.time_ns())
    logs=output/'launch-logs';logs.mkdir(exist_ok=True)
    env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','HCPG_ROOT','MEDSHIELD_FRONTEND_CONFIG')}
    env.update(cfg['environment']);env.update(PYTHONPATH=str(ROOT),PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
    try:
        f=(logs/(launch_id+'-backend.log')).open('x',encoding='utf-8');handles.append(f)
        args=[sys.executable,str(ROOT/'experiments/p0_http_observer.py'),'--trace',str(logs/(launch_id+'-tool-trace.jsonl')),'--tool-source',str(Path(cfg['core_root'])/'hcpg/trusted.py'),'--',*cfg['args']]
        backend=subprocess.Popen(args,cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=f,stderr=subprocess.STDOUT,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));processes.append(backend)
        import httpx
        credential=json.loads((Path(cfg['clients'])/'workspace.json').read_bytes())['credential']
        for _ in range(100):
            if backend.poll() is not None:raise RuntimeError('BACKEND_START_FAILED_CHECK_PRIVATE_LOGS')
            try:
                with httpx.Client(trust_env=False,timeout=1) as client:
                    if client.get('http://127.0.0.1:8765/v2/catalog',headers={'X-Demo-Credential':credential}).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.1)
        else:raise RuntimeError('BACKEND_START_TIMEOUT')
        if not no_ui:
            py=Path(frontend_python).resolve() if frontend_python else ROOT/'frontend/.venv/Scripts/python.exe'
            if not py.is_file():raise RuntimeError('FRONTEND_ENVIRONMENT_NOT_INSTALLED')
            for name,port in (('workspace',8501),('reviewer',8502)):
                f=(logs/(launch_id+'-'+name+'.log')).open('x',encoding='utf-8');handles.append(f)
                front_env={**env,'MEDSHIELD_FRONTEND_CONFIG':str(Path(cfg['clients'])/(name+'.json'))}
                # Do not delegate backend signing/review secrets to the UI process.
                for k in list(front_env):
                    if k.startswith('MEDSHIELD_') and k!='MEDSHIELD_FRONTEND_CONFIG':front_env.pop(k)
                entry=ui_entry if name=='workspace' else 'app.py'
                if entry in ('v2_app.py','v3_app.py'):
                    front_env['MEDSHIELD_V2_PROFILE']=str(output/'v2-profile.json')
                    front_env['MEDSHIELD_V2_PROFILE_PIN']=(output/'v2-profile.sha256').read_text().strip()
                stop=logs/(launch_id+'-'+name+'.stop');ui_stops.append(stop)
                p=subprocess.Popen([str(py),'-m','demo.ui_process','--port',str(port),'--stop-file',str(stop),'--entrypoint',entry],cwd=ROOT/'frontend',env=front_env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));processes.append(p)
                for _ in range(100):
                    if p.poll() is not None:raise RuntimeError('OWNED_UI_START_FAILED_CHECK_PRIVATE_LOGS')
                    try:
                        with httpx.Client(trust_env=False,timeout=1) as check:
                            if check.get(f'http://127.0.0.1:{port}/_stcore/health').status_code==200:break
                    except httpx.HTTPError:pass
                    time.sleep(.1)
                else:raise RuntimeError('OWNED_UI_START_TIMEOUT')
            print('Workspace: http://127.0.0.1:8501\nIndependent Reviewer: http://127.0.0.1:8502',flush=True)
        print('REAL_LOCAL_HTTP ready. Ctrl+C or stdin STOP ends only owned processes.',flush=True)
        while all(p.poll() is None for p in processes):
            line=sys.stdin.readline()
            if not line or line.strip()=='STOP':break
        if any(p.poll() is not None for p in processes):raise RuntimeError('OWNED_PROCESS_STOPPED_CHECK_PRIVATE_LOGS')
    except KeyboardInterrupt:pass
    finally:
        ui_failed=False
        for p,stop in reversed(list(zip(processes[1:],ui_stops))):
            try:
                if p.poll() is None:stop.write_text('STOP');p.wait(timeout=15)
                if p.returncode!=0:ui_failed=True
            except (OSError,subprocess.TimeoutExpired):ui_failed=True
        if processes and processes[0].poll() is None:
            p=processes[0];p.stdin.write('STOP\n');p.stdin.flush()
            try:p.wait(timeout=15)
            except subprocess.TimeoutExpired:p.terminate();p.wait();raise RuntimeError('GRACEFUL_BACKEND_STOP_FAILED')
        for f in handles:f.close()
        if ui_failed:raise RuntimeError('OWNED_UI_STOP_FAILED_CHECK_PRIVATE_LOGS')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=('prepare','run'));parser.add_argument('--output',type=Path,required=True);parser.add_argument('--core-root',type=Path,default=CORE);parser.add_argument('--no-ui',action='store_true');a=parser.parse_args()
    if a.command=='prepare':prepare(a.output,a.core_root)
    else:run(a.output,a.no_ui)
