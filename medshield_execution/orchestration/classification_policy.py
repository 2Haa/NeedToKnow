"""Trusted post-inference rejection. Never infer authorization from a class score."""
import math
from dataclasses import dataclass
LABELS=('appointment','lab_report','medication_consult','mental_health_support','general_consult')
UNAVAILABLE_MODELS=frozenset({'rbt3-service-v4-d2'})  # Real v4-appointment-5 rejection decision mismatch.
@dataclass(frozen=True)
class ClassificationPolicy:
    model_id:str
    weights_sha256:str
    threshold:float
    policy_version:str='rejection-policy-v2'
    def __post_init__(self):
        if not self.model_id or len(self.weights_sha256)!=64 or any(c not in '0123456789abcdef' for c in self.weights_sha256):raise ValueError('MODEL_PIN_REQUIRED')
        if not math.isfinite(self.threshold) or not 0<self.threshold<1:raise ValueError('REJECTION_THRESHOLD_REQUIRED')
    def classify(self,logits,*,model_id,weights_sha256):
        if (model_id,weights_sha256)!=(self.model_id,self.weights_sha256):raise ValueError('MODEL_BINDING_MISMATCH')
        if len(logits)!=len(LABELS) or any(not math.isfinite(float(x)) for x in logits):raise ValueError('INVALID_CLASSIFICATION_OUTPUT')
        values=[float(x) for x in logits];m=max(values);scores=[math.exp(x-m) for x in values];den=sum(scores);best=max(range(len(values)),key=lambda i:values[i]);confidence=scores[best]/den
        return {'service_category':LABELS[best] if confidence>=self.threshold else 'human_review','policy_version':self.policy_version,'diagnosis':False,'external_release_authorized':False}

@dataclass(frozen=True)
class EligibilityClassificationPolicy:
    """Five category scores plus one learned rejection score, all from secure output.

    Eligibility is an abstention mechanism, not patient consent or clinical advice.
    Thresholds must come from a pinned validation-only calibration manifest.
    """
    model_id:str
    weights_sha256:str
    threshold:float
    rejection_cutoff:float
    policy_version:str='rejection-policy-v3-aux'
    def __post_init__(self):
        if not self.model_id or len(self.weights_sha256)!=64 or any(c not in '0123456789abcdef' for c in self.weights_sha256):raise ValueError('MODEL_PIN_REQUIRED')
        if not math.isfinite(self.threshold) or not 0<=self.threshold<1 or not math.isfinite(self.rejection_cutoff):raise ValueError('VALIDATED_THRESHOLDS_REQUIRED')
    def classify(self,logits,*,model_id,weights_sha256):
        if (model_id,weights_sha256)!=(self.model_id,self.weights_sha256):raise ValueError('MODEL_BINDING_MISMATCH')
        if len(logits)!=6 or any(not math.isfinite(float(x)) for x in logits):raise ValueError('INVALID_CLASSIFICATION_OUTPUT')
        values=[float(x) for x in logits[:5]];e=[math.exp(v-max(values)) for v in values];best=max(range(5),key=lambda i:values[i]);confidence=e[best]/sum(e)
        accepted=confidence>=self.threshold and float(logits[5])<self.rejection_cutoff
        return {'service_category':LABELS[best] if accepted else 'human_review','policy_version':self.policy_version,'diagnosis':False,'external_release_authorized':False}
