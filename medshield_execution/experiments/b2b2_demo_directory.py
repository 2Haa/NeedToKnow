"""Offline SYNTHETIC directory for illustrating independent-review policy."""
import argparse,hashlib,json
from pathlib import Path
from medshield3.authorization.demo import demo_directory
from medshield3.authorization.models import IdentityDirectory


def main():
    p=argparse.ArgumentParser(description='Create public synthetic identities and example review policy, never clinical authorization')
    p.add_argument('--out',required=True);p.add_argument('--tenant',required=True);p.add_argument('--anchor-principal',required=True)
    args=p.parse_args()
    doc=json.loads(demo_directory(tenant=args.tenant,anchor_principal=args.anchor_principal).model_dump_json())
    for subject in doc['subjects']:
        for grant in subject['grants']:
            if subject['principal_id']==args.anchor_principal and grant['template']=='privacy_evaluation':grant['review_fields']=['visit_week']
            if subject['principal_id']=='researcher' and grant['template']=='research_stats':grant['review_operations']=['mean']
    payload=IdentityDirectory.model_validate(doc).model_dump_json().encode('utf-8')
    with Path(args.out).open('xb') as f:f.write(payload)
    print('MEDSHIELD_DIRECTORY_PIN='+hashlib.sha256(payload).hexdigest())
    print('SYNTHETIC PUBLIC CREDENTIALS ONLY - NEVER USE WITH REAL PATIENT DATA')

if __name__=='__main__':main()
