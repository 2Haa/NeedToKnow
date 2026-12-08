"""Synthetic experiment: trusted lookup of pinned public word embeddings, secret encoder and head."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time
from contextlib import contextmanager

sys.path.insert(0,'/home/lee')
from secure_probe import nonlinear,start,ppd,pb,jnp,np,FlaxBertModel,BertTokenizerFast
from transformers.models.bert.modeling_flax_bert import FlaxBertEmbeddings


@contextmanager
def word_vectors(words):
    original=FlaxBertEmbeddings.__call__
    def embed(layer,input_ids,token_type_ids,position_ids,attention_mask,deterministic=True):
        typed=layer.token_type_embeddings(token_type_ids.astype('i4'))
        pos=layer.position_embeddings(position_ids.astype('i4'))
        return layer.dropout(layer.LayerNorm(words+typed+pos),deterministic=deterministic)
    FlaxBertEmbeddings.__call__=embed
    try:yield
    finally:FlaxBertEmbeddings.__call__=original


def split(values,bits):
    mask=(1<<bits)-1
    left=np.frombuffer(secrets.token_bytes(values.size*4),dtype=np.uint32).reshape(values.shape)&mask
    right=((values.astype(np.int64)-left.astype(np.int64))&mask).astype(np.uint32)
    return left,right


def native_word_shares(device,words):
    """Trusted input encodes float32 with native SPU IO. Deliver each rank only its own share."""
    import pickle
    from spu import api as spu_api
    from spu.utils.distributed_impl import SPU,ValueWrapper
    words=np.ascontiguousarray(words,dtype=np.float32)
    if words.shape!=(1,32,768) or not np.isfinite(words).all():raise ValueError('invalid public embedding input')
    secret=pb.Visibility.VIS_SECRET
    pieces=spu_api.Io(2,device.runtime_config).make_shares(words,secret,-1)
    assert len(device.node_clients)==len(pieces)==2
    refs=[];size=0
    def receive(server,piece):return piece
    for client,piece in zip(device.node_clients,pieces):
        wrapped=ValueWrapper(words.shape,words.dtype,secret,piece)
        size+=len(pickle.dumps(wrapped));refs.append(client.run(receive,wrapped))
    return SPU.Object(device,refs,words.shape,words.dtype,secret),size


def main():
    root=Path(os.environ['MEDSHIELD_WORD_RUN']);case=json.loads((root/'case.json').read_bytes());public=case['variant']!='original';native=case['variant']=='native_words'
    assert case['variant'] in ('original','public_words','native_words') and os.environ['SPU_BB_SET_IEQUAL_BITS']=='16'
    modeldir=Path('/mnt/medshield-data/models/rbt3');deploy=modeldir.parent/'service_v4';manifest=json.loads((deploy/'deployment.json').read_bytes());spec=manifest['models']['rbt3-service-v4-d3']
    for file,digest in manifest['encoder_sha256'].items():
        with (modeldir/file).open('rb') as f:
            h=hashlib.sha256()
            for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
            assert h.hexdigest()==digest
    assert hashlib.sha256((deploy/spec['head_file']).read_bytes()).hexdigest()==spec['head_sha256']
    model=FlaxBertModel.from_pretrained(modeldir,local_files_only=True,add_pooling_layer=False);tok=BertTokenizerFast.from_pretrained(modeldir,local_files_only=True)
    assert len(tok(case['text'])['input_ids'])<=32
    x=tok(case['text'],padding='max_length',max_length=32,truncation=False,return_tensors='np')
    z=np.load(deploy/spec['head_file']);params={'encoder':model.params,'kernel':jnp.asarray(z['kernel']),'bias':jnp.asarray(z['bias'])}
    def evaluate(p,i,m):return model(input_ids=i,attention_mask=m,params=p['encoder'],train=False).last_hidden_state[:,0,:]@p['kernel']+p['bias']
    t=time.perf_counter();reference=np.asarray(evaluate(params,x['input_ids'],x['attention_mask']));cpu=time.perf_counter()-t
    prep=time.perf_counter();p=params;equivalence=None
    if public:
        # Only the word table from the public HFL checkpoint is used by the trusted input end.
        # Learned service head, later encoder layers and runtime states stay on their original roles.
        embeddings=dict(model.params['embeddings']);word_table=embeddings.pop('word_embeddings')['embedding'];words=np.asarray(word_table)[x['input_ids']]
        integers=np.rint(words*65536).astype(np.int64);assert np.isfinite(words).all() and np.all((-8388608<=integers)&(integers<8388608))
        if not native:share_a,share_b=split(integers+8388608,24)
        p={**params,'encoder':{**model.params,'embeddings':embeddings}}
        with word_vectors(jnp.asarray(integers.astype(np.float32)/65536)):
            plain_variant=np.asarray(evaluate(p,np.zeros_like(x['input_ids']),x['attention_mask']))
        equivalence=float(np.max(np.abs(reference-plain_variant)))
    else:share_a,share_b=split(x['input_ids'],16)
    mask_a,mask_b=split(x['attention_mask'],16);prep_seconds=time.perf_counter()-prep
    repo=Path('/home/lee/OpenBumbleBee');conf=json.loads((repo/'examples/python/conf/2pc.json').read_bytes());rt=conf['devices']['SPU']['config']['runtime_config'];assert (rt['protocol'],rt['field'],rt['fxp_fraction_bits'])==('CHEETAH','FM64',16);rt['fxp_exp_iters']=8
    config=root/'runtime.json';config.write_text(json.dumps(conf));start(repo,config,conf);ppd.init(conf['nodes'],conf['devices'])
    begin=time.perf_counter();weights=ppd.device('P2')(lambda v:v)(p)
    device=ppd.device('SPU');masks=[ppd.device(party)(lambda v:v)(value) for party,value in zip(('P1','P2'),(mask_a,mask_b))]
    if native:
        secret_words,serialized_bytes=native_word_shares(device,words);inputs=[secret_words,*masks];payload_bytes=None
    else:
        inputs=[ppd.device(party)(lambda v:v)(value) for party,value in zip(('P1','P2'),(share_a,share_b))]+masks
        payload_bytes=sum(v.nbytes for v in (share_a,share_b,mask_a,mask_b));serialized_bytes=None
    def secure(parameters,*args):
        c,d=args[-2:]
        mask=((c+d)&jnp.uint32(65535)).astype(jnp.int32)
        with nonlinear():
            if native:
                with word_vectors(args[0]):return evaluate(parameters,jnp.zeros((1,32),dtype=jnp.int32),mask)
            a,b=args[:2]
            if public:
                signed=(((a+b)&jnp.uint32(16777215)).astype(jnp.int32)-8388608).astype(jnp.float32)
                with word_vectors(signed*(1./65536)):return evaluate(parameters,jnp.zeros((1,32),dtype=jnp.int32),mask)
            return evaluate(parameters,((a+b)&jnp.uint32(65535)).astype(jnp.int32),mask)
    opts=pb.CompilerOptions();opts.enable_optimize_denominator_with_broadcast=True
    spu=time.perf_counter();result=np.asarray(ppd.get(ppd.device('SPU')(secure,copts=opts)(weights,*inputs)));elapsed=time.perf_counter()-spu
    decision=lambda v:int(v[:5].argmax()) if float(v[5])<spec['rejection_cutoff'] else 'human_review'
    error=float(np.max(np.abs(result-reference)));same=decision(result[0])==decision(reference[0]);label=bool(result[0,:5].argmax()==reference[0,:5].argmax())
    report={'scope':'PINNED_PUBLIC_WORD_TABLE_SYNTHETIC_ONLY','model_id':'rbt3-service-v4-d3','variant':case['variant'],'cpu_logits':reference.tolist(),'spu_logits':result.tolist(),
            'cpu_seconds':cpu,'spu_seconds':elapsed,'transfer_and_spu_seconds':time.perf_counter()-begin,'trusted_prep_and_cpu_variant_check_seconds':prep_seconds,
            'cpu_variant_error':equivalence,'max_abs_error':error,'decision_equal':same,'label_equal':label,'cpu_decision':decision(reference[0]),'spu_decision':decision(result[0]),
            'passed':error<=.05 and same and label and (equivalence is None or equivalence<=.01),'input_payload_bytes_both_parties':payload_bytes,'serialized_native_embedding_share_bytes_both_parties':serialized_bytes,
            'exact_protocol_bytes':None,'fxp_fraction_bits':16,'exp_iters':8,'IEQUAL_bits':16,'protocol':'CHEETAH','field':'FM64','applies_to_private_embedding_tables':False}
    (root/'result.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':main()
