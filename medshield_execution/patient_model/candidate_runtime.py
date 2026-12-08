"""Versioned local experiment only. Never install a production capability here."""
import hashlib
import json
import math
from pathlib import Path

from orchestration.algorithms import Capability
from orchestration.classification_policy import EligibilityClassificationPolicy, UNAVAILABLE_MODELS
from orchestration.durable_adapter import DurableBumbleBeeAdapter
from orchestration.vmware_transport import VmwareBertTransport

# Frozen v4 d2 failed a real request after its 14 numerical smoke runs.
# Keep the version for historical reconciliation, deny all new dispatches.


def read_verified_candidate(repo, evidence, model_id):
    manifest_bytes = (Path(repo) / 'config/patient_classification/candidate_v4.json').read_bytes()
    manifest = json.loads(manifest_bytes)
    spec = manifest['models'][model_id]
    root = Path(evidence)
    experiment = json.loads((root / 'resident_smoke_spec.json').read_bytes())
    rows = json.loads((root / 'resident_smoke_results.json').read_bytes())
    if experiment['namespace'] != hashlib.sha256(manifest_bytes).hexdigest():
        raise ValueError('EXPERIMENT_MODEL_DIGEST_MISMATCH')
    expected = {(sample, depth) for sample in range(7) for depth in (2, 3)}
    if len(rows) != len(expected) or {(r['sample'], r['depth']) for r in rows} != expected:
        raise ValueError('INCOMPLETE_NUMERICAL_EVIDENCE')
    for r in rows:
        error = r['max_abs_error']
        if not (r['passed'] is True and r['label_equal'] is True and r['decision_equal'] is True
                and math.isfinite(error) and 0 <= error <= .05):
            raise ValueError('FAILED_NUMERICAL_EVIDENCE')
    return manifest, spec


def verify_native_pilot(folder,spec):
    data=json.loads((Path(folder)/'results.json').read_bytes())
    if len(data)!=1:raise ValueError('NATIVE_PILOT_REQUIRED')
    row=data[0];a=row.get('cpu_logits',[[]])[0];b=row.get('spu_logits',[[]])[0]
    if not (len(a)==len(b)==6 and all(math.isfinite(x) for x in a+b)):raise ValueError('INVALID_NATIVE_SCORES')
    def decision(scores):return (max(range(5),key=scores.__getitem__), scores[5]<spec['rejection_cutoff'])
    if (row.get('variant')!='native_words' or row.get('model_id')!='rbt3-service-v4-d3' or row.get('passed') is not True
            or row.get('exit_code')!=0 or max(abs(x-y) for x,y in zip(a,b))>.05 or decision(a)!=decision(b)
            or tuple(row.get(k) for k in ('protocol','field','fxp_fraction_bits','exp_iters','IEQUAL_bits'))!=('CHEETAH','FM64',16,8,16)):
        raise ValueError('NATIVE_PILOT_NOT_VERIFIED')

def local_candidate(root, model_id, spec, credentials, prepare_shares,*,native=False):
    algorithm = 'bumblebee_lightweight' if native or spec['depth'] == 2 else 'bumblebee_baseline'
    version = model_id + ('-exp8-native-words-v2' if native else '-exp8-cold-v1')
    storage=model_id+('-native' if native else '')
    transport = VmwareBertTransport('D:/soft1/vmrun.exe', 'D:/VMs/Ubuntu 64 位.vmx',
        Path(root) / ('runner-' + storage), credentials, prepare_shares,
        algorithm_id=algorithm, version=version, head_sha256=spec['head_sha256'],
        numerical_profile='accurate_exp8', model_id=model_id,word_profile='native_words' if native else 'token_ids')
    capability = Capability(algorithm_id=algorithm, installed=True, executable=True,
        verified=model_id not in UNAVAILABLE_MODELS, version=version, task_types=('CLASSIFICATION',), operations=('inference',),
        models=(model_id,), input_format='opaque_two_party_share_reference',
        output_format='trusted_result_reference', security_boundary='COLLOCATED_TRUSTED_DEMO',
        threat_model='TRUSTED_DRIVER_CPU_REFERENCE', max_absolute_error=.05,
        availability='UNAVAILABLE' if model_id in UNAVAILABLE_MODELS else 'SYNTHETIC_LOCAL_DEMO')
    adapter = DurableBumbleBeeAdapter(Path(root) / ('adapter-' + storage + '.sqlite'), capability, transport)
    policy = EligibilityClassificationPolicy(model_id, spec['head_sha256'],
        spec['confidence_threshold'], spec['rejection_cutoff'])
    return adapter, transport, policy
