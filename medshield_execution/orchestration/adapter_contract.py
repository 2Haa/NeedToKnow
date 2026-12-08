"""Data contracts for a future verified BumbleBee host integration.

These records carry provenance. They do not verify a gate receipt or release results.
"""
from typing import Literal

from pydantic import Field, model_validator

from .algorithms import OpaqueJob
from .models import Strict

AlgorithmId = Literal["bumblebee_baseline", "bumblebee_lightweight"]
EngineState = Literal["UNAVAILABLE", "READY", "RUNNING", "COMPLETED", "FAILED", "CANCELLED", "EXECUTION_UNCERTAIN"]


class AuthorizedBinding(Strict):
    """Persisted by the trusted host after it authenticates and validates a job."""

    job_id: str = Field(min_length=16, max_length=128)
    authorized_principal: str = Field(min_length=1, max_length=256)
    task_purpose: Literal["research", "privacy_evaluation", "treatment"]
    algorithm_id: AlgorithmId
    snapshot: str = Field(min_length=8, max_length=128)
    workload_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    required_security: Literal["two_party_mpc"]
    job: OpaqueJob


class ExecutionMeasurement(Strict):
    elapsed_ms: float = Field(ge=0)
    peak_memory_bytes: int | None = Field(default=None, ge=0)
    communication_bytes: int | None = Field(default=None, ge=0)
    measurement_reference: str = Field(min_length=8, max_length=128)


class EngineReceipt(Strict):
    job_id: str = Field(min_length=16, max_length=128)
    algorithm_id: AlgorithmId
    algorithm_version: str = Field(min_length=1, max_length=128)
    state: EngineState
    result_reference: str | None = Field(default=None, min_length=8, max_length=128)
    diagnostics_reference: str | None = Field(default=None, min_length=8, max_length=128)
    measurements: ExecutionMeasurement | None = None

    @model_validator(mode="after")
    def terminal_result(self):
        if (self.result_reference is not None) != (self.state == "COMPLETED"):
            raise ValueError("RESULT_REFERENCE_REQUIRES_COMPLETED_ENGINE")
        return self
