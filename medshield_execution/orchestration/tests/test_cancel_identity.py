"""TEST_ONLY proc snapshots: never turn an unreadable unknown process into success."""
import ast
from pathlib import Path
import pytest

class Proc:
    name='123'
    def __init__(self):self.tick='10';self.denied=False;self.state='S'
    def __truediv__(self,name):self.file=name;return self
    def read_text(self):
        fields=[self.state,'1','123']+['0']*16+[self.tick]
        return '123 (worker) '+' '.join(fields)
    def read_bytes(self):
        if self.denied:raise PermissionError()
        return b'BB_JOB_DIR=/bound\0'

def scanner(proc):
    source=Path(__file__).resolve().parents[2]/'patient_model/cancel_job.py'
    tree=ast.parse(source.read_text())
    function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='live_members')
    class Directory:
        def iterdir(self):return [proc]
    env={'Path':lambda _:Directory(),'pid':123,'expected':b'BB_JOB_DIR=/bound','verified_members':set()}
    exec(compile(ast.Module(body=[function],type_ignores=[]),str(source),'exec'),env)
    return env['live_members']

def test_verified_dying_process_still_counts_as_live():
    p=Proc();scan=scanner(p);assert scan()==[123]
    p.denied=True;assert scan()==[123]
    p.state='Z';assert scan()==[]

def test_unreadable_unknown_process_remains_failure():
    p=Proc();p.denied=True
    with pytest.raises(RuntimeError,match='IDENTITY_UNREADABLE'):scanner(p)()

def test_reused_pid_does_not_inherit_identity():
    p=Proc();scan=scanner(p);assert scan()==[123]
    p.tick='11';p.denied=True
    with pytest.raises(RuntimeError,match='IDENTITY_UNREADABLE'):scan()
