"""Owned synthetic HTTP smoke; creates a new external deployment and preserves it."""
import argparse,json,os,subprocess,sys,time
from pathlib import Path
import httpx
from .competition import prepare,ROOT
from .verify_frontend import run

def smoke(output):
    output=Path(output).resolve()
    if output.exists():raise ValueError('OUTPUT_EXISTS_PRESERVE_EVIDENCE')
    prepare(output/'deployment')
    log=(output/'service-process.log').open('x',encoding='utf-8')
    p=subprocess.Popen([sys.executable,'-m','demo.competition','run','--no-ui','--output',str(output/'deployment')],cwd=ROOT,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    cfg=json.loads((output/'deployment/clients/workspace.json').read_bytes())
    try:
        for _ in range(100):
            if p.poll() is not None:raise RuntimeError('OWNED_SERVICE_START_FAILED')
            try:
                with httpx.Client(trust_env=False,timeout=1) as c:
                    if c.get('http://127.0.0.1:8765/v2/catalog',headers={'X-Demo-Credential':cfg['credential']}).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.1)
        else:raise RuntimeError('OWNED_SERVICE_START_TIMEOUT')
        run(output/'deployment',output/'receipts')
    finally:
        if p.poll() is None:
            p.stdin.write('STOP\n');p.stdin.flush();p.wait(timeout=20)
        log.close()
    if p.returncode!=0:raise RuntimeError('OWNED_SERVICE_STOP_FAILED')
    print('REAL_LOCAL_HTTP smoke and graceful stop completed. Evidence retained at '+str(output))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);a=parser.parse_args();smoke(a.output)
