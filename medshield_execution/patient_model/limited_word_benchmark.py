"""Start just the synthetic benchmark under the logged-in user's delegated cgroup."""
import os,sys,re
from pathlib import Path

if __name__=='__main__':
    if sys.argv[1:4]!=['--mode','formal','--native-format']:raise ValueError('expected frozen formal schedule')
    extra=sys.argv[4:]
    if extra and (len(extra)!=2 or extra[0]!='--run-id' or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',extra[1])):raise ValueError('invalid run ID')
    runtime=f'/run/user/{os.getuid()}'
    os.environ.update(XDG_RUNTIME_DIR=runtime,DBUS_SESSION_BUS_ADDRESS=f'unix:path={runtime}/bus')
    cmd=['systemd-run','--user','--scope','--quiet','-p','MemoryHigh=5G','-p','MemoryMax=6G','-p','MemorySwapMax=8G',sys.executable,str(Path(__file__).resolve().with_name('run_public_word_experiment.py')),*sys.argv[1:],'--limit-scope']
    os.execvp(cmd[0],cmd)
