"""Real frozen PDP/PEP/evidence/reviewer -> P0 -> EVCG HTTP acceptance.
Synthetic administrator prepares independent credentials and grants. Ordinary
requests cannot select identity, change the semantic gate, or access model receipts.
"""
import argparse,json
from pathlib import Path
from experiments.p0_http import Lab,DEFAULT_CORE
from experiments.stage_one.run import PINS,serve,write
from orchestration.local_json import LocalJSON,ModelFailure,plan_task
from orchestration.reports import approved_report
from orchestration.models import TaskPlan
from orchestration.evcg import ReviewPipeline
from orchestration.trusted_host import create_app

def run(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    lab=Lab(output/"deployment",DEFAULT_CORE,scope="GLOBAL")
    caller=LocalJSON(PINS,diagnostics=output/"model-private")
    pipeline=ReviewPipeline(caller)
    app=create_app(lab.root,lab.config,lab.pin,lab.directory,lab.dpin,lab.approval,
        evidence_path=lab.evidence,evidence_pin=lab.epin,review_secret=lab.review_secret,
        p0_config=lab.p0,p0_pin=lab.ppin,semantic_review=pipeline)
    results=[]
    released_statistics=[]
    # Plan before any tool invocation; original task evidence & independent review remain mandatory.
    goal="统计全体合成患者人数和平均年龄"
    plan=plan_task(goal,snapshot=lab.data.snapshots["D1"],expected_digest=PINS["qwen3:4b"],caller=caller)
    write(output/"planning-private.json",plan)
    with serve(app) as client:
        lab.client=client
        if plan["status"]=="READY":
            for task in plan["plan"]["tasks"]:
                proposal=TaskPlan.model_validate(task).proposal()
                result,tid,approval,key=lab.submit(proposal,who="researcher",review=True)
                released_statistics.append(result)
                results.append({"kind":"PLANNED_STATISTIC","status":result["status"],"request_id":key,
                    "approval":approval["status"],"task_id":tid})
        else:results.append({"kind":"PLANNING","status":plan["status"]})
        # True cases use the authenticated privacy-evaluation identity and existing receipts.
        for field in ("department","age_band","visit_week"):
            result,tid,approval,key=lab.submit({"statistic":"fact","field":field,"entity_ref":"case-R17","cohort":{}},
                template="privacy_evaluation",review=True)
            results.append({"kind":"A3","field":field,"status":result["status"],"request_id":key,"approval":approval["status"]})
        # Exercise P0 public-background count chain via original task/PDP/evidence API.
        for tags in ("XAB","XAC","XBC"):
            result,tid,approval,key=lab.submit({"statistic":"count","field":"age","cohort":{"tags":tags}},who="researcher")
            results.append({"kind":"P0_COUNT","status":result["status"],"request_id":key})
        checked=lab.audit()
        lab.client=None
    report_status = "UNAVAILABLE"
    try:
        report = approved_report(released_statistics, caller)
        if report:
            write(output/"report-private.json", report)
            report_status = "VERIFIED_REFERENCES"
    except (ModelFailure, ValueError):
        report_status = "REPORT_NOT_RELEASED"
    write(output/"model-events.json",caller.events);write(output/"evidence-receipts.json",pipeline.receipts)
    safe={"transport":"REAL_LOCAL_HTTP","authorization":"ORIGINAL_PDP_PEP_EVIDENCE_REVIEW",
        "review_mode":"SYNTHETIC_TEST_AUTOMATED","report_status":report_status,"results":results,"unverifiable":checked["unverifiable"],
        "delivery_classification":"POSSIBLY_DELIVERED","model_calls":len(caller.events)}
    write(output/"summary.json",safe)
    print(json.dumps(safe,ensure_ascii=False),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",required=True);a=p.parse_args();run(a.output)
