"""Read-only guest reconciliation for the bounded native benchmark. Never signals a process."""
import json
from pathlib import Path

root=Path('/mnt/medshield-data/experiments/public_word_formal_6g_v3')
progress=json.loads((root/'progress.json').read_bytes());pg=progress.get('pgid');group=[]
for p in Path('/proc').iterdir():
    if not p.name.isdecimal():continue
    try:
        stat=(p/'stat').read_text().rsplit(')',1)[1].split()
        if int(stat[2])==pg and stat[0]!='Z':group.append(int(p.name))
    except (OSError,IndexError,ValueError):continue
sup=Path('/proc')/str(progress.get('supervisor_pid'))
live=sup.is_dir();result=(root/'results.json').exists()
record={'last_reported':progress,'supervisor_pid_exists':live,'live_group_members':group,'results_present':result,
        'verified_state':'UNFINISHED_WITHOUT_LIVE_WORKER' if not live and not group and not result else 'RECONCILE',
        'exact_exit_cause':'UNKNOWN','stable_speedup_established':False}
(root/'reconciliation.json').write_text(json.dumps(record,indent=2))
