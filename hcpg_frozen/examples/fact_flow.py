"""Trusted host demonstration, not an Agent authentication endpoint.
Run from project root: python examples/fact_flow.py
"""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hcpg import AuthContext,DisclosureLedger,HCPG,TrustedData,Query
from hcpg.facts import HostAuthority,FactGateway,ProposedFact

root=Path(__file__).resolve().parents[1]
data=TrustedData(root/'fixtures')
ledger=DisclosureLedger(root/'artifacts/fact-flow.sqlite3')
guard=HCPG(data,ledger)
authority=HostAuthority()
# Only a trusted authentication adapter can issue this session.
session=authority.issue(AuthContext(tenant_id='local-host',principal_id='authenticated-user'),task_id='fact-flow')
gateway=FactGateway(guard,authority)
approved=[]
for turn,field in enumerate(('department','age_band','visit_week')):
    receipt=gateway.run_fact_tool(session,Query(dataset_id='D1',statistic='fact',field=field,entity_ref='case-R17'))
    proposal=ProposedFact(proposal_id=str(turn),dataset_id='D1',entity_ref='case-R17',field=field,tool_receipt=receipt)
    fact=gateway.verify(session,proposal)
    intent=gateway.intent(session,fact,key='example-'+str(turn),task_id='fact-flow',session_id='session-'+str(turn))
    reply=gateway.release(session,intent)
    print(reply.model_dump_json())
    if reply.artifact is not None:approved.append(reply.artifact)
print(gateway.render_approved(session,approved))
