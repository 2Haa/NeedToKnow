"""Experimental host-only EVCG adapter around the frozen P0 application factory.
No new HTTP endpoints or low-trust configuration. Production launcher is unchanged.
Construction runs once, before the service accepts requests.
"""
import threading
from .evcg import ReviewPipeline,protect
_LOCK=threading.RLock()

def create_app(*args,semantic_review,**kwargs):
    if not isinstance(semantic_review,ReviewPipeline):raise ValueError("TRUSTED_PIPELINE_REQUIRED")
    if not kwargs.get("p0_config") or not kwargs.get("p0_pin"):raise ValueError("PINNED_P0_REQUIRED")
    import medshield3.p0_config as module
    from medshield3.b2a_server import create_b2a_app
    # Narrow startup dependency injection. The subclass retains every original
    # P0 pin, authority, identity and continuity check. No frozen file is edited.
    with _LOCK:
        parent=module.P0Deployment
        class ReviewedDeployment(parent):
            def initialize(self,guard):
                data,ledger,core=super().initialize(guard)
                return data,ledger,protect(core,semantic_review)
        module.P0Deployment=ReviewedDeployment
        try:
            app=create_b2a_app(*args,**kwargs)
            app.state.semantic_review=semantic_review
            return app
        finally:
            module.P0Deployment=parent
