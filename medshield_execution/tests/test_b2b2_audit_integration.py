from test_b2a_service import installation,task,approve,headers


def test_fixed_audit_status_requires_authenticated_approved_auditor(installation):
    c,*_=installation;tid=task(c,'auditor','audit_review').json()['task_id']
    assert c.get(f'/v2/tasks/{tid}/audit-summary',headers=headers('auditor')).status_code==403
    assert approve(c,'auditor',tid,[{'statistic':'audit','field':'audit_status'}]).status_code==200
    r=c.get(f'/v2/tasks/{tid}/audit-summary',headers=headers('auditor'))
    assert r.json()=={'status':'RELEASED','artifact':{'artifact_type':'audit_static_status','policy_version':'B2A-1','scope':'static_status_only','authorization_enforcement':'CHECKED'}}
    assert c.get(f'/v2/tasks/{tid}/audit-summary',headers=headers('researcher')).status_code==403


def test_audit_query_parameters_are_not_silently_ignored(installation):
    c,*_=installation;tid=task(c,'auditor','audit_review').json()['task_id']
    assert approve(c,'auditor',tid,[{'statistic':'audit','field':'audit_status'}]).status_code==200
    r=c.get(f'/v2/tasks/{tid}/audit-summary?window=1',headers=headers('auditor'))
    assert r.json()=={'status':'NOT_RELEASED','artifact':None}


def test_fixed_audit_budget_is_enforced(installation):
    c,*_=installation;tid=task(c,'auditor','audit_review').json()['task_id']
    assert approve(c,'auditor',tid,[{'statistic':'audit','field':'audit_status'}]).status_code==200
    statuses=[c.get(f'/v2/tasks/{tid}/audit-summary',headers=headers('auditor')).json()['status'] for _ in range(6)]
    assert statuses==['RELEASED']*5+['NOT_RELEASED']


def test_audit_identity_cannot_create_patient_or_research_task(installation):
    c,*_=installation
    assert task(c,'auditor','treatment_patient').status_code==403
    assert task(c,'auditor','privacy_evaluation').status_code==403
    assert task(c,'auditor','research_stats').status_code==403


def test_research_identity_cannot_create_audit_task(installation):
    c,*_=installation
    assert task(c,'researcher','audit_review').status_code==403
