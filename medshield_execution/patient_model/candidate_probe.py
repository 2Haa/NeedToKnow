"""Pinned v4 model worker, separate from v1; same protocol, no plaintext fallback."""
import os,sys,json,time,hashlib
from pathlib import Path
from contextlib import nullcontext
ROOT=Path(os.environ['BB_JOB_DIR']).resolve();assert ROOT.parent==Path('/mnt/medshield-data/jobs')
request=json.loads((ROOT/'request.json').read_text());assert request['synthetic_only'] is True
model_id=request['model_id'];assert model_id in ('rbt3-service-v4-d3','rbt3-service-v4-d2')
DEPLOY=Path('/mnt/medshield-data/models/service_v4');manifest=json.loads((DEPLOY/'deployment.json').read_text());spec=manifest['models'][model_id]
assert request['head_sha256']==spec['head_sha256'] and request['numerical_profile']=='accurate_exp8'
# Import upstream helpers without activating the old v1 job binding.
os.environ.pop('BB_JOB_DIR');sys.path.insert(0,'/home/lee')
from secure_probe import nonlinear,cls_only_final_layer,start,ppd,pb,jnp,np,FlaxBertModel,BertTokenizerFast
os.environ['BB_JOB_DIR']=str(ROOT)
from transformers import BertConfig

def main():
 path=Path('/mnt/medshield-data/models/rbt3');headpath=DEPLOY/spec['head_file']
 assert headpath.parent==DEPLOY and hashlib.sha256(headpath.read_bytes()).hexdigest()==spec['head_sha256']
 for name,digest in manifest['encoder_sha256'].items():
  h=hashlib.sha256()
  with (path/name).open('rb') as f:
   for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
  assert h.hexdigest()==digest,'ENCODER_PIN_MISMATCH'
 full=FlaxBertModel.from_pretrained(path,local_files_only=True,add_pooling_layer=False);depth=spec['depth'];encoder=dict(full.params)
 if depth<full.config.num_hidden_layers:
  encoder['encoder']=dict(encoder['encoder']);encoder['encoder']['layer']={str(i):encoder['encoder']['layer'][str(i)] for i in range(depth)}
  config=full.config.to_dict();config['num_hidden_layers']=depth;model=FlaxBertModel(BertConfig.from_dict(config),add_pooling_layer=False,_do_init=False)
 else:model=full
 head=np.load(headpath);assert head['kernel'].shape==(768,6) and head['bias'].shape==(6,)
 params={'encoder':encoder,'kernel':jnp.asarray(head['kernel']),'bias':jnp.asarray(head['bias'])}
 p1=json.loads((ROOT/'P1.json').read_text());p2=json.loads((ROOT/'P2.json').read_text())
 for part in (p1,p2):assert set(part)=={'input_ids','attention_mask'} and all(len(v)==32 and all(type(x) is int and 0<=x<65536 for x in v) for v in part.values())
 x={k:((np.array([p1[k]],dtype=np.uint32)+np.array([p2[k]],dtype=np.uint32))&65535).astype(np.int32) for k in p1};assert np.all(x['input_ids']<21128) and np.all((x['attention_mask']==0)|(x['attention_mask']==1))
 def evaluate(p,i,m):return model(input_ids=i,attention_mask=m,params=p['encoder'],train=False).last_hidden_state[:,0,:]@p['kernel']+p['bias']
 t=time.perf_counter();reference=np.asarray(evaluate(params,x['input_ids'],x['attention_mask']));cpu=time.perf_counter()-t
 repo=Path('/home/lee/OpenBumbleBee');conf=json.loads((repo/'examples/python/conf/2pc.json').read_text());runtime=conf['devices']['SPU']['config']['runtime_config'];assert (runtime['protocol'],runtime['field'],runtime['fxp_fraction_bits'])==('CHEETAH','FM64',16);runtime['fxp_exp_iters']=8
 config=ROOT/'runtime.json';config.write_text(json.dumps(conf));start(repo,config,conf);ppd.init(conf['nodes'],conf['devices'])
 native=request.get('word_profile','token_ids')=='native_words'
 if native:
  assert model_id=='rbt3-service-v4-d3' and request['algorithm_version']==model_id+'-exp8-native-words-v2' and os.environ.get('BB_ENGINE')=='lite'
  from public_word_probe import native_word_shares,word_vectors
  embeddings=dict(params['encoder']['embeddings']);table=embeddings.pop('word_embeddings')['embedding']
  # Same explicitly trusted synthetic driver that computed the CPU reference. No new recipient of tokens.
  secret_words,word_share_bytes=native_word_shares(ppd.device('SPU'),np.asarray(table)[x['input_ids']])
  params={**params,'encoder':{**params['encoder'],'embeddings':embeddings}}
 keys=('attention_mask',) if native else ('input_ids','attention_mask')
 shares=[ppd.device(party)(lambda v:v)(np.array([part[k]],dtype=np.uint32)) for k in keys for party,part in (('P1',p1),('P2',p2))]
 if native:shares.insert(0,secret_words)
 weights=ppd.device('P2')(lambda v:v)(params);engine=os.environ.get('BB_ENGINE','original');assert engine in ('original','lite')
 def secure(p,*parts):
  c,d=parts[-2:];m=jnp.bitwise_and(c+d,jnp.uint32(65535)).astype(jnp.int32)
  if native:
   with nonlinear(),word_vectors(parts[0]):return evaluate(p,jnp.zeros((1,32),dtype=jnp.int32),m)
  a,b=parts[:2];i=jnp.bitwise_and(a+b,jnp.uint32(65535)).astype(jnp.int32)
  with nonlinear(),(cls_only_final_layer() if engine=='lite' else nullcontext()):return evaluate(p,i,m)
 opts=pb.CompilerOptions();opts.enable_optimize_denominator_with_broadcast=True;t=time.perf_counter();got=np.asarray(ppd.get(ppd.device('SPU')(secure,copts=opts)(weights,*shares)));elapsed=time.perf_counter()-t
 def decision(v):
  e=np.exp(v[:5].astype(np.float64)-v[:5].max());return int(v[:5].argmax()) if float((e/e.sum()).max())>=spec['confidence_threshold'] and float(v[5])<spec['rejection_cutoff'] else 'human_review'
 error=float(np.max(np.abs(reference-got)));same=decision(reference[0])==decision(got[0]);label=bool(reference[0,:5].argmax()==got[0,:5].argmax())
 result={'model_id':model_id,'depth':depth,'engine':engine,'numerical_profile':'accurate_exp8','job_id':request['job_id'],'task_id':request['task_id'],'head_sha256':spec['head_sha256'],'cpu_logits':reference.tolist(),'spu_logits':got.tolist(),'cpu_seconds':cpu,'spu_seconds':elapsed,'max_abs_error':error,'label_equal':label,'decision_equal':same,'cpu_decision':decision(reference[0]),'spu_decision':decision(got[0]),'passed':error<=.05 and same and label,'max_allowed_error':.05,'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'fxp_exp_iters':8,'iequal_bits':16,'synthetic_only':True,'release_authorized':False}
 if native:result.update(word_profile='native_words',algorithm_version=request['algorithm_version'],serialized_word_share_bytes=word_share_bytes)
 (ROOT/('secure_result_'+engine+'_shares16.json')).write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()
