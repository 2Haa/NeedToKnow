"""Evaluator-only passive tool trace and graceful stdin stop; no HTTP admin API."""
import argparse,importlib,json,runpy,sys,threading
from pathlib import Path
import uvicorn


def main():
    p=argparse.ArgumentParser();p.add_argument('--trace',type=Path,required=True);p.add_argument('--tool-source',type=Path,required=True);p.add_argument('args',nargs=argparse.REMAINDER);a=p.parse_args()
    target=str(a.tool_source.resolve());lock=threading.Lock()
    def profile(frame,event,arg):
        if event in ('call','return') and frame.f_code.co_filename==target and frame.f_code.co_name=='prepare':
            with lock:
                with a.trace.open('a',encoding='utf-8') as out:out.write(json.dumps({'function':'TrustedData.prepare','phase':event,'source':target})+'\n')
    class ControlledServer(uvicorn.Server):
        def run(self,*args,**kwargs):
            def stop():
                if sys.stdin.readline().strip()=='STOP':self.should_exit=True
            threading.Thread(target=stop,daemon=True).start()
            return super().run(*args,**kwargs)
    uvicorn.Server=ControlledServer
    importlib.import_module('uvicorn.main').Server=ControlledServer
    sys.setprofile(profile);threading.setprofile(profile)
    sys.argv=['medshield3.b2a_server',*(a.args[1:] if a.args[:1]==['--'] else a.args)]
    try:runpy.run_module('medshield3.b2a_server',run_name='__main__')
    finally:sys.setprofile(None);threading.setprofile(None)


if __name__=='__main__':main()
