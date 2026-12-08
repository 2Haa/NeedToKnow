"""Public Streamlit CLI with a host-owned stop marker, no HTTP stop endpoint.

The optional supervisor bridges stdin STOP to that local marker. The signal is
raised inside the UI process. No framework patch, taskkill or external PID access.
"""
import _thread,argparse,os,signal,subprocess,sys,threading,time,tempfile
from pathlib import Path

def run(port,stop_file=None,entrypoint='app.py'):
    root=Path(__file__).resolve().parents[1]
    if entrypoint not in ('app.py','v2_app.py','v3_app.py'):raise ValueError('UNKNOWN_UI_ENTRYPOINT')
    def control():
        while not stop_file.is_file():time.sleep(.1)
        # Wait for Streamlit's own SIGINT handler, which schedules shutdown on
        # its event loop. Never call its server internals from another thread.
        for _ in range(200):
            handler=signal.getsignal(signal.SIGINT)
            if getattr(handler,'__module__','')=='streamlit.web.bootstrap':break
            time.sleep(.05)
        _thread.interrupt_main()
        # On Windows a pending Python interrupt alone may not wake an idle
        # IOCP loop. A localhost health read wakes our own UI, without an
        # internal server hook, protected API call or external PID operation.
        import httpx
        try:
            with httpx.Client(timeout=2,trust_env=False) as client:client.get(f'http://127.0.0.1:{port}/_stcore/health')
        except httpx.RequestError:pass
    if stop_file is not None:
        if stop_file.exists():raise ValueError('STOP_FILE_ALREADY_EXISTS')
        threading.Thread(target=control,daemon=True).start()
    sys.argv=['streamlit','run',str(root/'frontend'/entrypoint),'--server.address','127.0.0.1','--server.port',str(port),'--server.headless','true','--browser.gatherUsageStats','false','--client.showErrorDetails','none']
    from streamlit.web.cli import main
    main()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,choices=(8501,8502,8503),default=8501);parser.add_argument('--stop-file',type=Path);parser.add_argument('--supervise',action='store_true');parser.add_argument('--entrypoint',choices=('app.py','v2_app.py','v3_app.py'),default='app.py');a=parser.parse_args()
    if not a.supervise:run(a.port,a.stop_file,a.entrypoint)
    else:
        stop=Path(tempfile.mkdtemp(prefix='MedShield-UI-control-'))/'stop'
        p=subprocess.Popen([sys.executable,'-m','demo.ui_process','--port',str(a.port),'--stop-file',str(stop),'--entrypoint',a.entrypoint],stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            print('UI ready to start. Type STOP then Enter to close this owned UI.',flush=True)
            while p.poll() is None:
                line=sys.stdin.readline()
                if not line or line.strip()=='STOP':break
        except KeyboardInterrupt:pass
        finally:
            if p.poll() is None:stop.write_text('STOP');p.wait(timeout=15)
        if p.returncode!=0:raise RuntimeError('OWNED_UI_PROCESS_FAILED')
