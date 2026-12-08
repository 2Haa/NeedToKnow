"""Bounded, process-local SPU executable cache. Never cache input shares or outputs.

Experimental internal-API integration: pin the SPU runtime and use a single trusted
worker. Namespace binds the model/algorithm/numerics deployment manifest digest.
"""
from collections import OrderedDict
from contextlib import contextmanager
import hashlib,threading,time

_owner=threading.Lock()

@contextmanager
def executable_cache(namespace,*,max_entries=8,function_type=None,secret_type=None,flatten=None):
    if len(namespace)!=64 or any(c not in '0123456789abcdef' for c in namespace):raise ValueError('DEPLOYMENT_DIGEST_REQUIRED')
    if type(max_entries) is not int or not 1<=max_entries<=32:raise ValueError('INVALID_CACHE_BOUND')
    if function_type is None:
        from spu.utils.distributed_impl import SPU
        from jax.tree_util import tree_flatten
        function_type=SPU.JaxFunction;secret_type=SPU.Object;flatten=tree_flatten
    if not _owner.acquire(blocking=False):raise RuntimeError('CACHE_REQUIRES_EXCLUSIVE_WORKER')
    original=function_type._compile_jax_func;entries=OrderedDict();stats={'hits':0,'misses':0,'compile_seconds':0.,'entries':0}
    def compile(self,fn,static_argnums,copts,*args,**kwargs):
        # Static arguments need additional partial-evaluation semantics; bypass.
        if static_argnums not in (None,(),[]):return original(self,fn,static_argnums,copts,*args,**kwargs)
        args_flat,tree=flatten((args,kwargs));signature=[]
        for value in args_flat:
            if isinstance(value,secret_type):
                signature.append(('secret',tuple(value.shape),str(value.dtype),str(value.vtype)))
            elif type(value) in (bool,int,float,str,bytes):
                signature.append(('public_scalar',type(value).__name__,repr(value)))
            else:
                import numpy as np
                array=np.asarray(value)
                if array.dtype.hasobject:return original(self,fn,static_argnums,copts,*args,**kwargs)
                signature.append(('public',array.shape,str(array.dtype),hashlib.sha256(array.tobytes()).digest()))
        key=(namespace,self.device,fn,str(tree),copts.SerializeToString(),tuple(signature))
        if key in entries:
            executable,out_tree=entries.pop(key);entries[key]=(executable,out_tree);stats['hits']+=1
            # Crucial: use THIS invocation's references, never the first input's refs.
            return executable,args_flat,out_tree
        start=time.perf_counter();executable,current_args,out_tree=original(self,fn,static_argnums,copts,*args,**kwargs)
        stats['compile_seconds']+=time.perf_counter()-start;stats['misses']+=1
        entries[key]=(executable,out_tree)
        if len(entries)>max_entries:entries.popitem(last=False)
        stats['entries']=len(entries);return executable,current_args,out_tree
    function_type._compile_jax_func=compile
    try:yield stats
    finally:
        function_type._compile_jax_func=original;entries.clear();_owner.release()
