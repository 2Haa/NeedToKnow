"""Inference-only final-layer CLS query reduction, preserving full keys/values.
Process-local patch: use only in a dedicated single-job runner. Not for token tasks.
"""
from contextlib import contextmanager
from transformers.models.bert.modeling_flax_bert import FlaxBertAttention

@contextmanager
def cls_only_final_layer():
    original=FlaxBertAttention.__call__
    hits=[]
    def call(self,hidden_states,attention_mask,layer_head_mask,key_value_states=None,init_cache=False,deterministic=True,output_attentions=False):
        path=tuple(self.scope.path)
        final=len(path)>=3 and path[-3:]==('layer',str(self.config.num_hidden_layers-1),'attention')
        if final:
            if self.causal or self.config.is_decoder or self.config.add_cross_attention or key_value_states is not None or init_cache or not deterministic or output_attentions:
                raise ValueError('CLS_OPTIMIZATION_UNSUPPORTED_MODE')
            hits.append({'query_before':hidden_states.shape[1],'query_after':1,'keys':hidden_states.shape[1]})
            key_value_states=hidden_states
            hidden_states=hidden_states[:,:1,:]
        return original(self,hidden_states,attention_mask,layer_head_mask,key_value_states,init_cache,deterministic,output_attentions)
    FlaxBertAttention.__call__=call
    try:yield hits
    finally:FlaxBertAttention.__call__=original
