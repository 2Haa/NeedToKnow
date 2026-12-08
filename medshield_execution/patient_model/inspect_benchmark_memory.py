"""Read-only guest memory evidence for one registered synthetic experiment."""
import json
import sys
from pathlib import Path


def kib_fields(path):
    fields={}
    for line in path.read_text().splitlines():
        name,value=line.split(':',1);parts=value.split()
        if len(parts)==2 and parts[1]=='kB':fields[name]=int(parts[0])
    return fields


def main():
    root=Path(sys.argv[1]).resolve()
    if root.parent!=Path('/mnt/medshield-data/experiments'):
        raise ValueError('experiment path required')
    supervisor=json.loads((root/'supervisor.json').read_bytes());group=supervisor['process_group']
    samples=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
            if int(fields[2])!=group or fields[0]=='Z':continue
            usage=kib_fields(proc/'smaps_rollup')
            samples.append({'pid':int(proc.name),'parent':int(fields[1]),'major_faults':int(fields[9]),
                            'pss_kib':usage.get('Pss'),'rss_kib':usage.get('Rss'),'swap_kib':usage.get('Swap')})
        except (OSError,ValueError,IndexError):continue
    memory=kib_fields(Path('/proc/meminfo'))
    report={'guest':{k:memory[k] for k in ('MemTotal','MemAvailable','SwapTotal','SwapFree')},'processes':samples,
            'scope':'owned experiment group at sample time only','units':'KiB'}
    (root/'memory_snapshot.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':main()
