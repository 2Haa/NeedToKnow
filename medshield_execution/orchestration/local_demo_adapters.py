"""Two real transports, explicitly restricted to colocated synthetic experiments.

These profiles are intentionally ineligible for the production scheduler. Their
verification scope is functional/numerical, not independent-party deployment.
Caller must serialize both engines; there is no implicit plaintext fallback.
"""
from pathlib import Path
from .algorithms import Capability
from .durable_adapter import DurableBumbleBeeAdapter
from .vmware_transport import VmwareBertTransport

def local_demo_adapters(root,manifest,credentials,prepare_shares):
    root=Path(root);adapters=[]
    numerical=manifest.get('default_numerical_profile','upstream4')
    if numerical not in ('upstream4','accurate_exp8'):raise ValueError('UNKNOWN_NUMERICAL_PROFILE')
    suffix='' if numerical=='upstream4' else '-exp8'
    for algorithm,engine in (('bumblebee_baseline','original'),('bumblebee_lightweight','lite')):
        profile=Capability(algorithm_id=algorithm,installed=True,executable=True,verified=True,version=f'rbt3-{engine}{suffix}-v1',task_types=('CLASSIFICATION',),operations=('inference',),models=(manifest['model_id'],),input_format='opaque_two_party_share_reference',output_format='trusted_result_reference',security_boundary='COLLOCATED_TRUSTED_DEMO',threat_model='TRUSTED_DRIVER_CPU_REFERENCE',max_absolute_error=.05,availability='SYNTHETIC_LOCAL_DEMO')
        transport=VmwareBertTransport('D:/soft1/vmrun.exe','D:/VMs/Ubuntu 64 位.vmx',root/(engine+'-runner'+suffix),credentials,prepare_shares,algorithm_id=algorithm,version=profile.version,head_sha256=manifest['files_sha256']['linear_head_v1.npz'],numerical_profile=numerical)
        adapters.append(DurableBumbleBeeAdapter(root/(engine+'-adapter'+suffix+'.sqlite'),profile,transport))
    return tuple(adapters)
