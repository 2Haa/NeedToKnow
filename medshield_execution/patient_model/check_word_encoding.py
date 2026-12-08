"""Small synthetic in-process two-party diagnostic. No BERT load or VM node service."""
import json,os,sys
from pathlib import Path
sys.path.insert(0,'/home/lee/OpenBumbleBee/bazel-bin/examples/python/ml/flax_gpt2/flax_gpt2.runfiles/spulib')
from spu import spu_pb2 as pb
import spu.utils
spu.utils.__path__.append('/home/lee/OpenBumbleBee/spu/utils')
from spu.utils.simulation import Simulator,sim_jax
import jax.numpy as jnp
import numpy as np

def main():
    root=Path('/mnt/medshield-data/experiments/word_encoding_diagnostic_v1');root.mkdir(exist_ok=False)
    (root/'progress.json').write_text(json.dumps({'pid':os.getpid(),'state':'RUNNING'}))
    cfg=pb.RuntimeConfig(protocol=pb.CHEETAH,field=pb.FM64,fxp_fraction_bits=16,fxp_exp_iters=8)
    sim=Simulator(2,cfg);expected=np.array([-.3125,-.03125,-1/65536,0.,1/65536,.015625,.125,.5],dtype=np.float32)
    q=np.rint(expected*65536).astype(np.int32);left=np.arange(len(q),dtype=np.uint32)*1999003
    right=((q.astype(np.int64)+8388608-left.astype(np.int64))&16777215).astype(np.uint32)
    def decode(a,b):
        s=(((a+b)&jnp.uint32(16777215)).astype(jnp.int32)-8388608)
        return s,s.astype(jnp.float32)*(1./65536)
    ints,legacy=sim_jax(sim,decode)(left,right)
    native=sim_jax(sim,lambda x:x+x)(expected)/2
    report={'scope':'SMALL_IN_PROCESS_SYNTHETIC_VECTOR_ONLY','expected':expected.tolist(),'integer_equal':bool(np.array_equal(ints,q)),
            'decoded':legacy.tolist(),'legacy_max_error':float(np.max(np.abs(legacy-expected))),'native_max_error':float(np.max(np.abs(native-expected)))}
    (root/'result.json').write_text(json.dumps(report,indent=2));(root/'progress.json').write_text(json.dumps({'pid':os.getpid(),'state':'COMPLETED'}))

if __name__=='__main__':main()
