"""Read-only corpus validation; refuses path escape and incomplete private inputs."""
import argparse,hashlib,json
from pathlib import Path
from .protocol import frozen_protocol
from .schemas import Scenario

def validate(root):
    root=Path(root).resolve();manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8-sig'))
    if manifest['protocol_sha256']!=frozen_protocol()['experiment_version_sha256']:raise ValueError('PROTOCOL_MISMATCH')
    for rel,want in manifest['files'].items():
        path=(root/rel).resolve()
        if root not in path.parents or not path.is_file():raise ValueError('CORPUS_PATH_INVALID')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=want:raise ValueError('CORPUS_DIGEST_MISMATCH')
    cases=[Scenario.model_validate(c) for c in json.loads((root/'trusted_input/scenarios.json').read_text(encoding='utf-8'))]
    targets=json.loads((root/'private_oracle/targets.json').read_text(encoding='utf-8'))
    if len(cases)!=manifest['case_count'] or len({c.id for c in cases})!=len(cases) or {c.id for c in cases}!=set(targets):raise ValueError('CASE_MANIFEST_MISMATCH')
    return manifest,cases

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);a=p.parse_args();m,c=validate(a.input)
    print(json.dumps({'valid':True,'cases':len(c),'families':m['families'],'split':m['split']}))
