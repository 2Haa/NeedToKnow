"""Trusted synthetic provisioning only. Never imported by the ordinary Agent UI."""
import argparse,hashlib,json
from pathlib import Path
from .competition import prepare,run,write

MODEL_DIGEST='359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7'

def prepare_v2(output, *, core=None):
    output=Path(output).resolve()
    if core is None:prepare(output)
    else:prepare(output, core)
    p0=json.loads((output/'backend/p0.json').read_bytes())
    profile={'version':'MEDSHIELD_ORCHESTRATION_V2','synthetic_only':True,'dataset':'D1','snapshot':p0['expected_snapshots']['D1'],'model_digest':MODEL_DIGEST,'hcpg_commit':p0['core_commit']}
    # Explicit display labels in new synthetic profiles only. They do not
    # change backend identity grants or the pinned dataset snapshot.
    profile["case_aliases"] = {"随访样本甲": "case-R17", "第一份复核记录": "case-R17",
                               "甲组观察记录": "case-R17", "随访样本乙": "case-H01"}
    write(output/'v2-profile.json',profile)
    (output/'v2-profile.sha256').write_text(hashlib.sha256((output/'v2-profile.json').read_bytes()).hexdigest(),encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=('prepare','run'));p.add_argument('--output',type=Path,required=True);p.add_argument('--no-ui',action='store_true');p.add_argument('--ui',choices=('v2','v3'),default='v2');p.add_argument('--frontend-python',type=Path);a=p.parse_args()
    if a.action=='prepare':prepare_v2(a.output)
    else:run(a.output,a.no_ui,ui_entry=a.ui+'_app.py',frontend_python=a.frontend_python)
