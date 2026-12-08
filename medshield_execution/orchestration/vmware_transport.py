"""Windows trusted-host VMware transport for the existing Linux SPU worker.
Credentials are supplied in memory by the launcher; never persisted or logged.
This transport is NOT registered as verified by default.
"""
import hashlib,json,os,subprocess,threading
from pathlib import Path
from .adapter_contract import EngineReceipt
from .classification_policy import UNAVAILABLE_MODELS

class VmwareBertTransport:
    def __init__(self,vmrun,vmx,private_root,credentials,prepare_shares,*,algorithm_id,version,head_sha256,numerical_profile='upstream4',model_id='rbt3-linear-head-v1',word_profile='token_ids'):
        self.vmrun=str(Path(vmrun).resolve());self.vmx=str(Path(vmx).resolve());self.root=Path(private_root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.credentials=credentials;self.prepare_shares=prepare_shares;self.algorithm_id=algorithm_id;self.version=version;self.head_sha256=head_sha256;self.lock=threading.Lock()
        self.engine={'bumblebee_baseline':'original','bumblebee_lightweight':'lite'}[algorithm_id]
        if numerical_profile not in ('upstream4','accurate_exp8'):raise ValueError('UNKNOWN_NUMERICAL_PROFILE')
        if numerical_profile=='accurate_exp8' and '-exp8-' not in version:raise ValueError('NUMERICAL_PROFILE_VERSION_REQUIRED')
        self.numerical_profile=numerical_profile
        if model_id not in ('rbt3-linear-head-v1','rbt3-service-v4-d3','rbt3-service-v4-d2'):raise ValueError('MODEL_NOT_SUPPORTED')
        if model_id!='rbt3-linear-head-v1' and (numerical_profile!='accurate_exp8' or model_id not in version):raise ValueError('CANDIDATE_MODEL_VERSION_REQUIRED')
        self.model_id=model_id
        if word_profile not in ('token_ids','native_words'):raise ValueError('UNKNOWN_WORD_PROFILE')
        if word_profile=='native_words' and (model_id!='rbt3-service-v4-d3' or self.engine!='lite' or not version.endswith('-native-words-v2')):raise ValueError('INVALID_NATIVE_WORD_BINDING')
        self.word_profile=word_profile
    def _command(self,operation,*args,timeout=45):
        if operation=='runProgramInGuest' and self.model_id!='rbt3-linear-head-v1':
            supervisor='/home/lee/run_native_probe.py' if self.word_profile=='native_words' else '/home/lee/run_candidate_probe.py'
            args=tuple(supervisor if a=='/home/lee/run_secure_probe.py' else a for a in args)
        user,password=self.credentials()
        result=subprocess.run([self.vmrun,'-gu',user,'-gp',password,operation,self.vmx,*map(str,args)],capture_output=True,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise RuntimeError('VMWARE_TRANSPORT_FAILED:'+operation+':'+str(result.returncode))
    def _paths(self,key):
        name=hashlib.sha256(key.encode()).hexdigest();local=self.root/name;local.mkdir(exist_ok=True)
        return local,'/mnt/medshield-data/jobs/'+name
    def _receipt(self,key,state,**kwargs):
        return EngineReceipt(job_id=key,algorithm_id=self.algorithm_id,algorithm_version=self.version,state=state,**kwargs).model_dump(mode='json')
    def start(self,key,job):
        if job.model_id!=self.model_id:raise ValueError('MODEL_NOT_SUPPORTED')
        if self.model_id in UNAVAILABLE_MODELS:raise ValueError('CANDIDATE_UNAVAILABLE_NUMERICAL')
        local,remote=self._paths(key)
        # Caller must serialize real runs across both engine instances.
        with self.lock:
            marker=local/'dispatched.json'
            if marker.exists():return self.status(key)
            parts=self.prepare_shares(key,job)  # trusted binding resolver, not user paths
            if set(parts)!= {'P1','P2'}:raise ValueError('TWO_PARTIES_REQUIRED')
            for party in ('P1','P2'):
                value=parts[party]
                if set(value)!= {'input_ids','attention_mask'} or any(len(v)!=32 or any(type(n)!=int or not 0<=n<65536 for n in v) for v in value.values()):raise ValueError('INVALID_INPUT_SHARES')
                (local/(party+'.json')).write_text(json.dumps(value))
            request={'job_id':key,'task_id':job.task_id,'model_id':job.model_id,'head_sha256':self.head_sha256,'synthetic_only':True,'numerical_profile':self.numerical_profile}
            if self.word_profile=='native_words':request.update(word_profile=self.word_profile,algorithm_version=self.version)
            (local/'request.json').write_text(json.dumps(request))
            self._command('runProgramInGuest','/bin/mkdir','-p',remote)
            self._command('runProgramInGuest','/bin/chmod','700',remote)
            for name in ('P1.json','P2.json','request.json'):self._command('copyFileFromHostToGuest',local/name,remote+'/'+name)
            # Persist uncertain dispatch BEFORE launch. Failure never means safe retry.
            marker.write_text(json.dumps({'job_id':key,'state':'EXECUTION_UNCERTAIN'}))
            self._command('runProgramInGuest','-noWait','/usr/bin/env','BB_JOB_DIR='+remote,'BB_ENGINE='+self.engine,'BB_NUMERICAL_PROFILE='+self.numerical_profile,'/home/lee/miniconda3/bin/python','/home/lee/run_secure_probe.py')
        return self._receipt(key,'RUNNING')
    def status(self,key):
        local,remote=self._paths(key)
        if not (local/'dispatched.json').exists():raise ValueError('UNKNOWN_DISPATCH')
        if (local/'cancel_ack.json').exists():
            ack=json.loads((local/'cancel_ack.json').read_text())
            if ack=={'state':'CANCELLED','job_id':key}:return self._receipt(key,'CANCELLED')
            raise ValueError('INVALID_CANCEL_ACK')
        try:
            # vmrun copies are not atomic. Publish only fully parsed snapshots.
            pending=local/('status-'+str(threading.get_ident())+'.pending')
            self._command('copyFileFromGuestToHost',remote+'/secure_job.json',pending)
            state=json.loads(pending.read_text())['state']
            os.replace(pending,local/'status.json')
        except Exception:return self._receipt(key,'EXECUTION_UNCERTAIN')
        if state in ('STARTING','RUNNING'):return self._receipt(key,'RUNNING')
        if state!='COMPLETED':
            try:
                self._command('copyFileFromGuestToHost',remote+'/cancel_ack.json',local/'cancel_ack.json')
                if json.loads((local/'cancel_ack.json').read_text())=={'state':'CANCELLED','job_id':key}:return self._receipt(key,'CANCELLED')
            except Exception:pass
            return self._receipt(key,'FAILED',diagnostics_reference='diag-'+hashlib.sha256(key.encode()).hexdigest())
        self._command('copyFileFromGuestToHost',remote+'/secure_result_'+self.engine+'_shares16.json',local/'private_result.json')
        r=json.loads((local/'private_result.json').read_text());request=json.loads((local/'request.json').read_text())
        if r.get('word_profile','token_ids')!=self.word_profile or request.get('word_profile','token_ids')!=self.word_profile:return self._receipt(key,'FAILED')
        if self.word_profile=='native_words' and r.get('algorithm_version')!=self.version:return self._receipt(key,'FAILED')
        if self.model_id!='rbt3-linear-head-v1' and (r.get('model_id')!=self.model_id or r.get('engine')!=self.engine):return self._receipt(key,'FAILED')
        if not r.get('passed') or any(r.get(k)!=request[k] for k in ('job_id','task_id','head_sha256')) or r.get('numerical_profile','upstream4')!=request.get('numerical_profile','upstream4'):return self._receipt(key,'FAILED')
        return self._receipt(key,'COMPLETED',result_reference='result-'+hashlib.sha256(key.encode()).hexdigest(),measurements={'elapsed_ms':r['spu_seconds']*1000,'measurement_reference':'measurement-'+hashlib.sha256(key.encode()).hexdigest()})
    def cancel(self,key):
        # Real cancellation must be acknowledged by a guest-side PID identity check.
        # Never claim cancellation just because this host lost its connection.
        current=self.status(key)
        if current['state'] in ('COMPLETED','FAILED','CANCELLED'):return current
        local,remote=self._paths(key)
        self._command('runProgramInGuest','/home/lee/miniconda3/bin/python','/home/lee/cancel_job.py',remote,timeout=35)
        self._command('copyFileFromGuestToHost',remote+'/cancel_ack.json',local/'cancel_ack.json')
        ack=json.loads((local/'cancel_ack.json').read_text())
        if ack!={'state':'CANCELLED','job_id':key}:raise RuntimeError('CANCEL_UNCONFIRMED')
        return self._receipt(key,'CANCELLED')
