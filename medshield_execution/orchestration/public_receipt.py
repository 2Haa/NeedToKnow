"""Allowlisted browser status fields. No facts, references, secrets or model prose."""
from typing import Literal
from .models import Strict


class PublicPrivacyReceipt(Strict):
    decision: Literal["ALLOW", "DENY", "REVIEW"]
    deterministic: Literal["PASSED", "BLOCKED"]
    scout: Literal["NO_CLAIM", "CLAIMS", "UNRESOLVED", "SKIPPED", "INCOMPLETE"]
    challenger: Literal["NO_CLAIM", "CLAIMS", "UNRESOLVED", "SKIPPED", "INCOMPLETE"]
    verification: Literal["NO_CLAIMS", "REFUTED", "VERIFIED_RISK", "UNRESOLVED", "NOT_RUN"]
