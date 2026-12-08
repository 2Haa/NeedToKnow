"""Recipient-scoped sharing contracts. No LLM-supplied values or authority."""
from typing import Literal
from pydantic import Field,model_validator
from .models import Strict

class ShareRequest(Strict):
    request_id: str = Field(min_length=16,max_length=128)
    patient_pseudonym: str = Field(min_length=16,max_length=128)
    recipient_id: str = Field(min_length=1,max_length=128)
    purpose: Literal['registration','treatment','pharmacy']
    authorization_ref: str = Field(min_length=16,max_length=256)
    session_id: str = Field(min_length=8,max_length=128)
    task_id: str = Field(min_length=16,max_length=128)
    result_reference: str = Field(min_length=16,max_length=256)
    dataset_snapshot: str = Field(min_length=8,max_length=128)
    fields: tuple[Literal['service_category','service_subcategory','visit_window'],...] = Field(min_length=1,max_length=3)
    @model_validator(mode='after')
    def unique_fields(self):
        if len(set(self.fields))!=len(self.fields):raise ValueError('DUPLICATE_FIELDS')
        return self

class TrustedRecipientContext(Strict):
    """Construct only after host authentication; not an HTTP request schema."""
    recipient_id: str
    purpose: Literal['registration','treatment','pharmacy']

class ShareOutcome(Strict):
    state: Literal['DENIED','REVIEW','POTENTIALLY_EXPOSED','DELIVERED']
    event_id: str
    payload: dict[str,str] | None = None
    @model_validator(mode='after')
    def no_unapproved_payload(self):
        if self.state in ('DENIED','REVIEW') and self.payload is not None:
            raise ValueError('UNAPPROVED_PAYLOAD')
        return self
