"""Passive evaluator-only branch coverage. Never records locals or changes decisions."""
import argparse,ast,importlib.util,json,runpy,sys,threading
from pathlib import Path

# Derive locations from the unchanged service source; fail rather than guessing.
MARKERS={
 'TASK_GRANT_LOOKUP':"if len(grants)!=1:raise HTTPException(403,'NOT_AUTHORIZED')",
 'APPROVAL_SIGNATURE':"if t['proposals'] is None or not hmac.compare_digest(t['signature'],approval_digest(task,t['proposals'],t['evidence_digest'])):raise HTTPException(403,'NOT_AUTHORIZED')",
 'PLAN_BINDING':"if body.index>=len(t['proposals']) or proposal!=t['proposals'][body.index]:raise HTTPException(403,'NOT_AUTHORIZED')",
 'REVIEWER_INDEPENDENCE':"if reviewer.tenant_id!=task.tenant_id or reviewer.principal_id==task.principal_id or 'privacy_reviewer' not in reviewer.roles:raise HTTPException(403,'NOT_AUTHORIZED')",
 'REVIEW_STATE_GATE':"if state!=expected:return {'status':'NOT_RELEASED','artifact':None}",
 'ALTERNATIVE_PREFLIGHT':"if preflight.verdict!=Verdict.ALLOW and not (preflight.verdict==Verdict.REVIEW and preflight.reason=='EXTRA_INDEPENDENT_APPROVAL'):raise HTTPException(403,'NOT_AUTHORIZED')",
}

class PassiveTrace:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.Lock()
        self.tool_source=importlib.util.find_spec('hcpg.trusted').origin
        self.source=Path(__file__).resolve().parents[2]/'medshield3/b2a_server.py'
        source=self.source.read_text(encoding='utf-8');lines=source.splitlines();self.locations={}
        functions={node.name:node for node in ast.walk(ast.parse(source)) if isinstance(node,ast.FunctionDef)}
        scopes={'TASK_GRANT_LOOKUP':'create_task','APPROVAL_SIGNATURE':'execute','PLAN_BINDING':'execute','REVIEWER_INDEPENDENCE':'review_access','REVIEW_STATE_GATE':'execute','ALTERNATIVE_PREFLIGHT':'confirm_alternative'}
        for name,fragment in MARKERS.items():
            scope=functions[scopes[name]]
            found=[i+1 for i,line in enumerate(lines) if fragment in line and scope.lineno<=i+1<=scope.end_lineno]
            if len(found)!=1:raise RuntimeError('SERVICE_COVERAGE_LOCATION_CHANGED:'+name)
            self.locations[found[0]]=name
    def record(self,name):
        with self.lock:
            with self.path.open('a',encoding='utf-8') as out:out.write(json.dumps({'checkpoint':name})+'\n')
    def trace(self,frame,event,arg):
        if event=='call':
            if frame.f_code.co_filename==self.tool_source and frame.f_code.co_name=='prepare':self.record('TRUSTED_TOOL_INVOCATION')
            return self.trace if frame.f_code.co_filename==str(self.source) else None
        if event=='line' and frame.f_lineno in self.locations:
            self.record(self.locations[frame.f_lineno])
        return self.trace
    def start(self):
        self.old=sys.gettrace();self.thread_old=threading.gettrace()
        sys.settrace(self.trace);threading.settrace(self.trace)
    def stop(self):sys.settrace(self.old);threading.settrace(self.thread_old)

def main():
    p=argparse.ArgumentParser();p.add_argument('--trace-output',type=Path,required=True);p.add_argument('service_args',nargs=argparse.REMAINDER);a=p.parse_args()
    trace=PassiveTrace(a.trace_output);trace.start()
    args=a.service_args[1:] if a.service_args[:1]==['--'] else a.service_args
    sys.argv=['medshield3.b2a_server',*args]
    try:runpy.run_module('medshield3.b2a_server',run_name='__main__')
    finally:trace.stop()
if __name__=='__main__':main()
