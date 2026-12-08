"""TEST_ONLY binding snapshots; actual runtime compatibility needs separate MPC runs."""
import pytest
from patient_model.compile_cache import executable_cache

class Secret:
    def __init__(self,ref,shape=(1,16),vtype='secret'):self.ref=ref;self.shape=shape;self.dtype='uint32';self.vtype=vtype
class Options:
    def __init__(self,v=b'one'):self.v=v
    def SerializeToString(self):return self.v
def flatten(v):
    args,kwargs=v;return list(args)+list(kwargs.values()),('tree',tuple(kwargs))
class Function:
    def __init__(self):self.device=object();self.calls=0
    def _compile_jax_func(self,fn,static,copts,*args,**kwargs):
        self.calls+=1;return 'executable-'+str(self.calls),flatten((args,kwargs))[0],'output-tree'
def context(**kw):return executable_cache('a'*64,function_type=Function,secret_type=Secret,flatten=flatten,**kw)

def test_cached_template_never_reuses_previous_input_reference():
    f=Function();fn=lambda:None;a=Secret('patient-a');b=Secret('patient-b')
    with context() as stats:
        x=f._compile_jax_func(fn,(),Options(),a);y=f._compile_jax_func(fn,(),Options(),b)
        assert x[0]==y[0] and y[1][0] is b and stats['hits']==1 and f.calls==1

def test_shape_visibility_options_and_public_values_invalidate():
    f=Function();fn=lambda:None
    with context():
        for secret,opt,public in [(Secret('a'),b'a',1),(Secret('b',(1,32)),b'a',1),(Secret('c',vtype='public'),b'a',1),(Secret('d'),b'b',1),(Secret('e'),b'a',2)]:
            f._compile_jax_func(fn,(),Options(opt),secret,public)
        assert f.calls==5

def test_context_is_exclusive_and_restores_even_on_failure():
    original=Function._compile_jax_func
    with pytest.raises(ValueError):
        with context():
            with pytest.raises(RuntimeError):
                with context():pass
            raise ValueError('TEST_ONLY')
    assert Function._compile_jax_func is original

def test_bounded_eviction_and_new_namespace_do_not_reuse():
    f=Function();fn=lambda:None
    with context(max_entries=1) as stats:
        for n in (1,2,1):f._compile_jax_func(fn,(),Options(),Secret(str(n)),n)
        assert stats['misses']==3 and stats['entries']==1
    with context():f._compile_jax_func(fn,(),Options(),Secret('fresh'),1)
    assert f.calls==4
