"""Exact finite-catalogue disclosure checker for synthetic experiments only.

This is an extension, not a replacement or modification of frozen HCPG math.
It makes no claim about real patient populations or clinical inference risk.
"""
import json

class SyntheticCatalogueRisk:
    def __init__(self,rows,minimum_survivors=2):
        if minimum_survivors<2 or len(rows)<minimum_survivors:raise ValueError('INVALID_CATALOGUE')
        self.rows=tuple(dict(r) for r in rows);self.minimum=minimum_survivors
    def __call__(self,request,values,history):
        known={}
        for facts in [json.loads(h['payload_json']) for h in history]+[values]:
            for k,v in facts.items():
                if k in known and known[k]!=v:return 'DENY'
                known[k]=v
        count=sum(all(row.get(k)==v for k,v in known.items()) for row in self.rows)
        return 'ALLOW' if count>=self.minimum else 'DENY'
