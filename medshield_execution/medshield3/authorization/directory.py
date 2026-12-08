"""Pinned trusted directory: credentials are high-entropy demo tokens, not identity claims."""
import hashlib,hmac
from pathlib import Path
from .models import IdentityDirectory

class DirectoryUnavailable(Exception):pass

class PinnedDirectory:
    def __init__(self,path,pin):
        self.path=Path(path).resolve();self.pin=pin
        if not pin or len(pin)!=64:raise DirectoryUnavailable('DIRECTORY_PIN_REQUIRED')
        self.read()
    def read(self):
        try:
            raw=self.path.read_bytes()
            if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),self.pin):raise DirectoryUnavailable('DIRECTORY_CHANGED')
            return IdentityDirectory.model_validate_json(raw)
        except DirectoryUnavailable:raise
        except Exception as e:raise DirectoryUnavailable('DIRECTORY_UNAVAILABLE') from e
    def authenticate(self,credential):
        if not isinstance(credential,str) or not 24<=len(credential)<=512:return None
        digest=hashlib.sha256(credential.encode()).hexdigest();found=None
        for subject in self.read().subjects:
            if hmac.compare_digest(digest,subject.credential_sha256):found=subject
        return found if found and found.account_status=='active' else None
