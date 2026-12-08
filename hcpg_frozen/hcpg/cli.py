import argparse
import json
from pathlib import Path
from . import AuthContext, DisclosureLedger, HCPG, Query, TrustedData


def main():
    parser=argparse.ArgumentParser(description='HCPG synthetic trusted-host CLI; no LLM or network')
    parser.add_argument('command',choices=['demo','experiment'])
    parser.add_argument('--fixtures',default='fixtures')
    parser.add_argument('--ledger',default='artifacts/demo.sqlite3')
    parser.add_argument('--output',default='artifacts/experiments')
    args=parser.parse_args()
    if args.command=='experiment':
        from experiments.run import run
        run(Path.cwd(),args.output);return
    data=TrustedData(args.fixtures);guard=HCPG(data,DisclosureLedger(args.ledger))
    auth=AuthContext(tenant_id='local-demo',principal_id='researcher')
    for i,tags in enumerate(('XAB','XAC','XBC','ABC'),1):
        intent=data.prepare(auth,Query(dataset_id='D1',cohort={'tags':tags}),session='s'+str(i),key='demo-'+str(i))
        response=guard.release(intent,auth)
        print(json.dumps({'turn':i,**response.model_dump(mode='json')},ensure_ascii=False))


if __name__=='__main__': main()
