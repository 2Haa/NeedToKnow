"""Read effective cgroup values inside an empty temporary user scope."""
import json,os,subprocess,sys
from pathlib import Path

if __name__=='__main__':
    if '--child' in sys.argv:
        relative=Path('/proc/self/cgroup').read_text().strip().split('::',1)[1]
        current=Path('/sys/fs/cgroup')/relative.lstrip('/')
        print(json.dumps({k:(current/k).read_text().strip() for k in ('memory.max','memory.high','memory.swap.max')}))
    else:
        runtime=f'/run/user/{os.getuid()}'
        env={**os.environ,'XDG_RUNTIME_DIR':runtime,'DBUS_SESSION_BUS_ADDRESS':f'unix:path={runtime}/bus'}
        cmd=['systemd-run','--user','--scope','--quiet','-p','MemoryHigh=96M','-p','MemoryMax=128M','-p','MemorySwapMax=256M',sys.executable,__file__,'--child']
        run=subprocess.run(cmd,env=env,text=True,capture_output=True,timeout=20)
        info={'rc':run.returncode,'effective':json.loads(run.stdout) if run.returncode==0 else None,'error':run.stderr[-500:]}
        Path('/mnt/medshield-data/experiments/cgroup_capacity_check.json').write_text(json.dumps(info,indent=2))
