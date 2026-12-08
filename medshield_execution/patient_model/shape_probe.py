"""Isolated synthetic shape experiment. Never truncates, never replaces deployed worker."""
import os,sys,json,time,hashlib,secrets
from pathlib import Path
from contextlib import nullcontext
ROOT=Path(os.environ['MEDSHIELD_SHAPE_RUN']).resolve()
assert ROOT.parent.name in ('shape_pilot_v1','shape_formal_v1')
sys.path.insert(0,'/home/lee')
from secure_probe import nonlinear,cls_only_final_layer,start,ppd,pb,jnp,np,FlaxBertModel,BertTokenizerFast

def main():
 case=json.loads((ROOT/'case.json').read_text());length=case['length'];assert length in (16,32)
 repo=Path('/home/lee/OpenBumbleBee');modeldir=Path('/mnt/medshield-data/models/rbt3');headpath=Path('/mnt/medshield-data/experiments/service_v1/linear_head.npz')
 assert hashlib.sha256(headpath.read_bytes()).hexdigest()=='0280c40812d0d4e63210f99213a628b6c22f6da14b20fbb2904c2206fc80f87b'
 init=time.perf_counter();tok=BertTokenizerFast.from_pretrained(modeldir,local_files_only=True);model=FlaxBertModel.from_pretrained(modeldir,local_files_only=True,add_pooling_layer=False)
 assert len(tok(case['text'])['input_ids'])<=length,'NO_TRUNCATION'
 x=tok(case['text'],padding='max_length',max_length=length,truncation=False,return_tensors='np');full=tok(case['text'],padding='max_length',max_length=32,truncation=False,return_tensors='np')
 h=np.load(headpath);params={'encoder':model.params,'kernel':jnp.asarray(h['kernel']),'bias':jnp.asarray(h['bias'])}
 def evaluate(p,i,m):return model(input_ids=i,attention_mask=m,params=p['encoder'],train=False).last_hidden_state[:,0,:]@p['kernel']+p['bias']
 cpu=time.perf_counter();reference=np.asarray(evaluate(params,full['input_ids'],full['attention_mask']));short=np.asarray(evaluate(params,x['input_ids'],x['attention_mask']));cpu_seconds=time.perf_counter()-cpu
 assert np.max(np.abs(reference-short))<=1e-4,'PADDING_EQUIVALENCE_FAILED'
 conf=json.loads((repo/'examples/python/conf/2pc.json').read_text());runtime=conf['devices']['SPU']['config']['runtime_config'];assert (runtime['protocol'],runtime['field'],runtime['fxp_fraction_bits'])==('CHEETAH','FM64',16);runtime['fxp_exp_iters']=8
 config=ROOT/'runtime.json';config.write_text(json.dumps(conf));start(repo,config,conf);ppd.init(conf['nodes'],conf['devices'])
 shares=[]
 for name in ('input_ids','attention_mask'):
  left=np.array([[secrets.randbits(16) for _ in range(length)]],dtype=np.uint32);right=((x[name].astype(np.int64)-left.astype(np.int64))%65536).astype(np.uint32)
  shares.extend([ppd.device('P1')(lambda v:v)(left),ppd.device('P2')(lambda v:v)(right)])
 weights=ppd.device('P2')(lambda v:v)(params)
 def secure(p,a,b,c,d):
  ids=jnp.bitwise_and(a+b,jnp.uint32(65535)).astype(jnp.int32);mask=jnp.bitwise_and(c+d,jnp.uint32(65535)).astype(jnp.int32)
  with nonlinear(),(cls_only_final_layer() if case['cls_lite'] else nullcontext()):return evaluate(p,ids,mask)
 opts=pb.CompilerOptions();opts.enable_optimize_denominator_with_broadcast=True;setup=time.perf_counter()-init
 t=time.perf_counter();got=np.asarray(ppd.get(ppd.device('SPU')(secure,copts=opts)(weights,*shares)));elapsed=time.perf_counter()-t
 def decision(v):
  e=np.exp(v.astype(np.float64)-v.max());return int(v.argmax()) if float((e/e.sum()).max())>=.30348186793592313 else 'human_review'
 error=float(np.max(np.abs(got-reference)));same=decision(got[0])==decision(reference[0]);labels=bool(np.array_equal(got.argmax(1),reference.argmax(1)))
 result={'scope':'SYNTHETIC_PUBLIC_SHAPE_EXPERIMENT','length':length,'cls_lite':case['cls_lite'],'cpu_seconds':cpu_seconds,'setup_seconds_including_cpu':setup,'spu_seconds':elapsed,'max_abs_error':error,'decision_equal':same,'argmax_equal':labels,'passed':error<=.05 and same and labels,'padding_cpu_error':float(np.max(np.abs(reference-short))),'cpu_logits':reference.tolist(),'spu_logits':got.tolist(),'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'fxp_exp_iters':8,'iequal_bits':16,'full_reference_shape':[1,32],'public_shape_leakage':True,'secret_content_routing':False}
 (ROOT/'result.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':main()
