from medshield3.authorization.demo import CREDENTIALS, demo_directory
from medshield3.authorization.models import TaskContext,ResourceAttributes,AuthorizationRequest

def build_request(subject,template,op,field,entity=None):
    g=next(x for x in subject.grants if x.template==template)
    task=TaskContext(task_id='task',session_id='session',tenant_id=subject.tenant_id,principal_id=subject.principal_id,template=g.template,role=g.role,purpose=g.purpose,dataset=g.dataset,snapshot='snapshot',required_fields=g.fields,necessity_ref=g.necessity_ref,expires_at=g.expires_at,policy_version=subject.policy_version)
    sensitivity={'patient':'patient_sensitive','audit':'audit_redacted'}.get(op,'aggregate')
    return AuthorizationRequest(subject=subject,task=task,resource=ResourceAttributes(dataset=g.dataset,snapshot='snapshot',operation=op,field=field,sensitivity=sensitivity,entity_ref=entity),now=100)
