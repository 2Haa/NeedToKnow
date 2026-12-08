"""Equal-lifecycle 3/2-layer experiment with retained model shares, fresh inputs.
Experimental synthetic worker; not registered as a production service.
"""
import os,sys,json,hashlib,time,secrets,gc,statistics,traceback
from pathlib import Path
from contextlib import nullcontext
ROOT=Path(os.environ['MEDSHIELD_RESIDENT_ROOT']);assert ROOT.name in ('resident_smoke_v1','resident_formal_v1','resident_smoke_bounded_v2','resident_formal_bounded_v2')
sys.path.insert(0,'/home/lee')
from secure_probe import nonlinear,cls_only_final_layer,start,ppd,pb,jnp,np,FlaxBertModel,BertTokenizerFast
from transformers import BertConfig
from compile_cache import executable_cache
from process_memory import GroupMemory

def atomic(name,value):
 p=ROOT/(name+'.pending');p.write_text(json.dumps(value,ensure_ascii=False,indent=2));p.replace(ROOT/name)
def main():
 started=time.perf_counter();deploy=Path('/mnt/medshield-data/models/service_v4');raw=(deploy/'deployment.json').read_bytes();manifest=json.loads(raw);namespace=hashlib.sha256(raw).hexdigest();modeldir=Path('/mnt/medshield-data/models/rbt3');repo=Path('/home/lee/OpenBumbleBee')
 for name,digest in manifest['encoder_sha256'].items():
  h=hashlib.sha256()
  with (modeldir/name).open('rb') as f:
   for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
  assert h.hexdigest()==digest
 full=FlaxBertModel.from_pretrained(modeldir,local_files_only=True,add_pooling_layer=False);tok=BertTokenizerFast.from_pretrained(modeldir,local_files_only=True)
 models={3:full};config=full.config.to_dict();config['num_hidden_layers']=2;models[2]=FlaxBertModel(BertConfig.from_dict(config),add_pooling_layer=False,_do_init=False)
 all_params={'encoder':full.params};specs={}
 for depth in (3,2):
  spec=manifest['models']['rbt3-service-v4-d'+str(depth)];headpath=deploy/spec['head_file'];assert hashlib.sha256(headpath.read_bytes()).hexdigest()==spec['head_sha256'];head=np.load(headpath);all_params['head'+str(depth)]={'kernel':jnp.asarray(head['kernel']),'bias':jnp.asarray(head['bias'])};specs[depth]=spec
 conf=json.loads((repo/'examples/python/conf/2pc.json').read_text());runtime=conf['devices']['SPU']['config']['runtime_config'];assert (runtime['protocol'],runtime['field'],runtime['fxp_fraction_bits'])==('CHEETAH','FM64',16);runtime['fxp_exp_iters']=8
 configuration=ROOT/'runtime.json';configuration.write_text(json.dumps(conf));start(repo,configuration,conf);ppd.init(conf['nodes'],conf['devices']);device=ppd.device('SPU')
 bounded=os.environ.get('MEDSHIELD_BOUNDED_MEMORY')=='1'
 if bounded:
  # Transfer one parameter at a time, releasing its owner-side plaintext reference
  # after sharing. Sending the entire tree creates a large transient RPC buffer.
  from jax.tree_util import tree_flatten,tree_unflatten
  leaves,tree=tree_flatten(all_params);secret_leaves=[];place=ppd.device('P2')(lambda x:x)
  for value in leaves:
   owner=place(value);placed,_=device._place_arguments(owner);secret_leaves.append(placed[0]);del owner,placed
  shared=tree_unflatten(tree,secret_leaves);del secret_leaves,leaves
 else:
  owner=ppd.device('P2')(lambda p:p)(all_params);placed,_=device._place_arguments(owner);shared=placed[0]
 def parameters(source,depth):
  encoder=dict(source['encoder']);encoder['encoder']=dict(encoder['encoder']);encoder['encoder']['layer']={str(i):encoder['encoder']['layer'][str(i)] for i in range(depth)}
  return {'encoder':encoder,**source['head'+str(depth)]}
 cpu_params={d:parameters(all_params,d) for d in (3,2)};secret_params={d:parameters(shared,d) for d in (3,2)}
 def evaluator(depth):
  def call(p,i,m):return models[depth](input_ids=i,attention_mask=m,params=p['encoder'],train=False).last_hidden_state[:,0,:]@p['kernel']+p['bias']
  return call
 evaluate={d:evaluator(d) for d in (3,2)}
 def secure_function(depth):
  def call(p,a,b,c,d):
   ids=jnp.bitwise_and(a+b,jnp.uint32(65535)).astype(jnp.int32);mask=jnp.bitwise_and(c+d,jnp.uint32(65535)).astype(jnp.int32)
   with nonlinear(),(cls_only_final_layer() if depth==2 else nullcontext()):return evaluate[depth](p,ids,mask)
  return call
 opts=pb.CompilerOptions();opts.enable_optimize_denominator_with_broadcast=True;functions={d:device(secure_function(d),copts=opts) for d in (3,2)}
 texts=['我想预约明天的门诊','想问两种药能否一起服用','最近焦虑想找人聊聊','想查看已经出的检验结果','医院有没有便民引导服务','突然严重胸痛呼吸困难','我要挂号并查询检查结果']
 warmups=[('warmup',0,0,3),('warmup',0,0,2)]
 order=warmups+[('check',i,0,d) for i in range(1,7) for d in (3,2)] if 'smoke' in ROOT.name else warmups+[('measure',i,r,d) for r in range(5) for i in range(3) for d in ((3,2) if (r+i)%2==0 else (2,3))]
 spec={'namespace':namespace,'order':order,'texts':texts,'models':manifest['models'],'shape':[1,32],'protocol':'CHEETAH','field':'FM64','fxp_fraction_bits':16,'iequal_bits':16,'exp_iters':8,'both_resident':True,'both_cached':True,'cpu_reference_every_request':True,'new_random_input_shares_every_request':True,'input_results_never_cached':True,'setup_seconds':time.perf_counter()-started,'scope':'SYNTHETIC_COLOCATED_EXPERIMENT','model_accuracy_cost':'see semantic_v4 frozen final, different head/encoder depth; not identical model outputs'};atomic('spec.json',spec);rows=[]
 with executable_cache(namespace) as cache:
  for index,(phase,sample,repeat,depth) in enumerate(order):
   if (ROOT/'STOP_AFTER_CURRENT').exists():atomic('progress.json',{'state':'STOPPED','pid':os.getpid(),'completed':len(rows)});return
   atomic('progress.json',{'state':'RUNNING','pid':os.getpid(),'index':index,'phase':phase,'depth':depth,'completed':len(rows)})
   mem=GroupMemory();mem.__enter__();begin=time.perf_counter();assert len(tok(texts[sample])['input_ids'])<=32
   x=tok(texts[sample],padding='max_length',max_length=32,truncation=False,return_tensors='np');t=time.perf_counter();plain=np.asarray(evaluate[depth](cpu_params[depth],x['input_ids'],x['attention_mask']));cpu=time.perf_counter()-t;shares=[]
   for name in ('input_ids','attention_mask'):
    left=np.array([[secrets.randbits(16) for _ in range(32)]],dtype=np.uint32);right=((x[name].astype(np.int64)-left.astype(np.int64))%65536).astype(np.uint32)
    shares.extend([ppd.device('P1')(lambda v:v)(left),ppd.device('P2')(lambda v:v)(right)])
   before=dict(cache);t=time.perf_counter();secure=functions[depth](secret_params[depth],*shares);got=np.asarray(ppd.get(secure));elapsed=time.perf_counter()-t;wall=time.perf_counter()-begin
   def decision(v):return int(v[:5].argmax()) if float(v[5])<specs[depth]['rejection_cutoff'] else 'human_review'
   error=float(np.max(np.abs(plain-got)));same=decision(plain[0])==decision(got[0]);labels=bool(plain[0,:5].argmax()==got[0,:5].argmax())
   row={'index':index,'phase':phase,'sample':sample,'repeat':repeat,'depth':depth,'cpu_seconds':cpu,'spu_seconds':elapsed,'request_wall_seconds':wall,'max_abs_error':error,'decision_equal':same,'label_equal':labels,'cpu_decision':decision(plain[0]),'spu_decision':decision(got[0]),'cpu_logits':plain.tolist(),'spu_logits':got.tolist(),'passed':error<=.05 and same and labels,'cache_hit_delta':cache['hits']-before['hits'],'cache_miss_delta':cache['misses']-before['misses'],'compile_seconds_delta':cache['compile_seconds']-before['compile_seconds'],'communication_bytes':None}
   mem.__exit__();row.update(mem.report());rows.append(row);atomic('results.json',rows);atomic(f'run_{index:02d}.json',row);del secure,shares;gc.collect()
   if not row['passed']:atomic('progress.json',{'state':'FAILED_NUMERIC','pid':os.getpid(),'completed':len(rows),'failed_index':index});return
  summary={'all_passed':True,'runs':len(rows),'cache':dict(cache),'stable_speedup_established':False}
  measured=[r for r in rows if r['phase']=='measure']
  if measured:
   median={d:statistics.median(r['spu_seconds'] for r in measured if r['depth']==d) for d in (3,2)};walls={d:statistics.median(r['request_wall_seconds'] for r in measured if r['depth']==d) for d in (3,2)}
   pairs=[{r['depth']:r for r in measured if r['sample']==i and r['repeat']==rep} for rep in range(5) for i in range(3)];wins=sum(p[2]['spu_seconds']<p[3]['spu_seconds'] for p in pairs);per={str(i):{str(d):statistics.median(r['spu_seconds'] for r in measured if r['sample']==i and r['depth']==d) for d in (3,2)} for i in range(3)}
   p95={d:sorted(r['spu_seconds'] for r in measured if r['depth']==d)[14] for d in (3,2)};reduction=1-median[2]/median[3];summary.update(secure_p95=p95,secure_p50=median,request_p50=walls,paired_wins=wins,pairs=15,per_sample=per,median_reduction=reduction,stable_speedup_established=reduction>=.2 and wins>=12 and all(v['2']<v['3'] for v in per.values()),cold_setup_seconds=spec['setup_seconds'],scope='THREE_FIXED_SYNTHETIC_INPUTS_WARM_COLOCATED_VM')
  atomic('summary.json',summary)
 atomic('progress.json',{'state':'COMPLETED','pid':os.getpid(),'completed':len(rows)})
if __name__=='__main__':
 try:main()
 except Exception:atomic('progress.json',{'state':'FAILED','pid':os.getpid(),'error':traceback.format_exc()});raise
