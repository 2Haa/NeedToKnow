"""Real two-party BERT + trained linear head probe, synthetic input only."""
import os,sys,json,time
from pathlib import Path
from contextlib import contextmanager, nullcontext
from bert_cls_lite import cls_only_final_layer
TRAINED=Path('/mnt/medshield-data/experiments/service_v1')
ROOT=Path(os.environ.get('BB_JOB_DIR',str(TRAINED))).resolve()
JOB_MODE='BB_JOB_DIR' in os.environ
if JOB_MODE:
 assert ROOT.parent==Path('/mnt/medshield-data/jobs') and ROOT.is_dir(), 'INVALID_JOB_DIRECTORY'
 request=json.loads((ROOT/'request.json').read_text())
 assert request['synthetic_only'] is True and request['model_id']=='rbt3-linear-head-v1'
 import hashlib
 assert hashlib.sha256((TRAINED/'linear_head.npz').read_bytes()).hexdigest()==request['head_sha256'], 'MODEL_PIN_MISMATCH'

ENGINE=os.environ.get('BB_ENGINE','original')
assert ENGINE in ('original','lite')
NUMERICS=os.environ.get('BB_NUMERICAL_PROFILE','upstream4')
assert NUMERICS in ('upstream4','accurate_exp8')
if JOB_MODE:assert request.get('numerical_profile','upstream4')==NUMERICS,'NUMERICAL_PROFILE_BINDING_MISMATCH'
repo=Path('/home/lee/OpenBumbleBee')
sys.path.insert(0,str(repo/'bazel-bin/examples/python/ml/flax_gpt2/flax_gpt2.runfiles/spulib'))
sys.path.insert(0,'/home/lee/medshield_work/interactive')
import jax,jax.numpy as jnp,jax.nn as jnn,flax.linen as fnn,numpy as np
import spu.intrinsic as intrinsic
import spu.spu_pb2 as pb
import spu.utils.distributed as ppd
from transformers import BertTokenizerFast,FlaxBertModel
from request_nodes import start
@contextmanager
def nonlinear():
 old=(jnn.gelu,fnn.gelu,jnn.softmax,fnn.softmax)
 def gelu(x,**kwargs):return intrinsic.spu_gelu(x)
 def softmax(x,axis=-1,where=None,initial=None):
  x=x-jnp.max(x,axis,where=where,initial=initial,keepdims=True)
  e=intrinsic.spu_neg_exp(x);return e/jnp.sum(e,axis,keepdims=True)
 jnn.gelu=fnn.gelu=gelu;jnn.softmax=fnn.softmax=softmax
 try:yield
 finally:jnn.gelu,fnn.gelu,jnn.softmax,fnn.softmax=old

def main():
 import hashlib
 def digest(stream):
  h=hashlib.sha256()
  for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
  return h.hexdigest()
 pinned={
  'flax_model.msgpack':'61171bca62daefbca3949cb811e5534b243f254d3dff76e0a7ed6ce1311868c7',
  'config.json':'e27980144e165b5842a6cebd327d0cbf197e5ea26ebe27a85352d0c02d02f406',
  'tokenizer.json':'53ff61207898738bbdc000f38abebef01041c8d23b6270c11855fc692d0a3ad6',
  'vocab.txt':'45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c',
  'tokenizer_config.json':'61785aeaba176fba6d6489f27dccfd2ddee6aee2af0e590451cab7d8b57e0874',
  'special_tokens_map.json':'303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3'}
 for name,expected in pinned.items():
  with (Path('/mnt/medshield-data/models/rbt3')/name).open('rb') as stream:
   assert digest(stream)==expected,'ENCODER_OR_TOKENIZER_PIN_MISMATCH'
 with (TRAINED/'linear_head.npz').open('rb') as stream:
  assert digest(stream)=='0280c40812d0d4e63210f99213a628b6c22f6da14b20fbb2904c2206fc80f87b','HEAD_PIN_MISMATCH'
 conf=json.loads((repo/'examples/python/conf/2pc.json').read_text())
 runtime=conf['devices']['SPU']['config']['runtime_config']
 assert runtime['protocol']=='CHEETAH' and runtime['field']=='FM64' and runtime['fxp_fraction_bits']==16
 if NUMERICS=='accurate_exp8':runtime['fxp_exp_iters']=8
 config=ROOT/'secure_runtime.json';config.write_text(json.dumps(conf));start(repo,config,conf);ppd.init(conf['nodes'],conf['devices'])
 tok=BertTokenizerFast.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True)
 model=FlaxBertModel.from_pretrained('/mnt/medshield-data/models/rbt3',local_files_only=True,add_pooling_layer=False)
 head=np.load(TRAINED/'linear_head.npz');params={'encoder':model.params,'kernel':jnp.array(head['kernel']),'bias':jnp.array(head['bias'])}
 if JOB_MODE:
  part1=json.loads((ROOT/'P1.json').read_text());part2=json.loads((ROOT/'P2.json').read_text())
  for part in (part1,part2):
   assert set(part)=={'input_ids','attention_mask'}
   assert all(len(part[k])==32 and all(type(v)==int and 0<=v<65536 for v in part[k]) for k in part), 'INVALID_SHARES'
  # CPU reference is evaluated only inside this explicitly trusted demo runner.
  inputs={k:((np.array([part1[k]],dtype=np.uint32)+np.array([part2[k]],dtype=np.uint32))&65535).astype(np.int32) for k in part1}
  assert np.all(inputs['input_ids']<21128) and np.all((inputs['attention_mask']==0)|(inputs['attention_mask']==1))
 else:
  inputs=tok('我想预约明天的门诊',padding='max_length',max_length=32,return_tensors='np',truncation=False)
 def evaluate(p,ids,mask):
  h=model(input_ids=ids,attention_mask=mask,params=p['encoder'],train=False).last_hidden_state[:,0,:]
  return h@p['kernel']+p['bias']
 t=time.perf_counter();plain=np.asarray(evaluate(params,inputs['input_ids'],inputs['attention_mask']));cpu=time.perf_counter()-t
 share_mode=JOB_MODE or os.environ.get('BB_SHARE_PROBE')=='1'
 if share_mode:
  import secrets
  # Trusted synthetic input preparation; each node receives only its own share.
  a=np.array([[secrets.randbits(16) for _ in range(32)]],dtype=np.uint32)
  b=((inputs['input_ids'].astype(np.int64)-a.astype(np.int64)) % 65536).astype(np.uint32)
  c=np.array([[secrets.randbits(16) for _ in range(32)]],dtype=np.uint32)
  d=((inputs['attention_mask'].astype(np.int64)-c.astype(np.int64)) % 65536).astype(np.uint32)
  if JOB_MODE:
   a=np.array([part1['input_ids']],dtype=np.uint32);b=np.array([part2['input_ids']],dtype=np.uint32)
   c=np.array([part1['attention_mask']],dtype=np.uint32);d=np.array([part2['attention_mask']],dtype=np.uint32)
  ids=ppd.device('P1')(lambda x:x)(a);mask=ppd.device('P1')(lambda x:x)(c)
  ids2=ppd.device('P2')(lambda x:x)(b);mask2=ppd.device('P2')(lambda x:x)(d)
 else:
  ids=ppd.device('P1')(lambda x:x)(inputs['input_ids']);mask=ppd.device('P1')(lambda x:x)(inputs['attention_mask'])
 weights=ppd.device('P2')(lambda x:x)(params)
 opts=pb.CompilerOptions();opts.enable_optimize_denominator_with_broadcast=True
 def secure(p,i,m):
  with nonlinear(), (cls_only_final_layer() if ENGINE=='lite' else nullcontext()):return evaluate(p,i,m)
 def secure_shares(p,a,b,c,d):
  # Modular uint32 addition must happen inside SPU, not in the control plane.
  i=jnp.bitwise_and(a+b,jnp.uint32(65535)).astype(jnp.int32);m=jnp.bitwise_and(c+d,jnp.uint32(65535)).astype(jnp.int32)
  return secure(p,i,m)
 t=time.perf_counter()
 value=ppd.device('SPU')(secure_shares,copts=opts)(weights,ids,ids2,mask,mask2) if share_mode else ppd.device('SPU')(secure,copts=opts)(weights,ids,mask)
 got=np.asarray(ppd.get(value));elapsed=time.perf_counter()-t
 error=float(np.max(np.abs(plain-got)));equal=bool(np.array_equal(plain.argmax(-1),got.argmax(-1)))
 result={'input_mode':'additive_uint16_explicit_mod' if share_mode else 'trusted_plain_party_input','engine':ENGINE,'state':'COMPLETED','model':'rbt3-linear-head-v1','input_shape':[1,32],'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'iequal_bits':os.environ.get('SPU_BB_SET_IEQUAL_BITS'),'cpu_seconds':cpu,'spu_seconds':elapsed,'cpu_logits':plain.tolist(),'spu_logits':got.tolist(),'max_abs_error':error,'label_equal':equal,'predeclared_max_error':.05,'passed':equal and error<=.05,'synthetic_only':True,'independent_party_deployment':False,'release_authorized':False}
 def decision(logits):
  e=np.exp(np.asarray(logits,dtype=np.float64)-np.max(logits));confidence=float(np.max(e/e.sum()))
  return int(np.argmax(logits)) if confidence>=0.30348186793592313 else 'human_review'
 cpu_decision=decision(plain[0]);spu_decision=decision(got[0])
 result.update(cpu_decision=cpu_decision,spu_decision=spu_decision,decision_equal=cpu_decision==spu_decision,acceptance_policy='logit_and_abstention_guard_v2')
 result.update(numerical_profile=NUMERICS,fxp_exp_iters=runtime['fxp_exp_iters'])
 result['passed']=result['passed'] and result['decision_equal']
 if JOB_MODE:result.update(job_id=request['job_id'],task_id=request['task_id'],head_sha256=request['head_sha256'])
 (ROOT/('secure_result_'+ENGINE+('_shares16' if share_mode else '')+'.json')).write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()

