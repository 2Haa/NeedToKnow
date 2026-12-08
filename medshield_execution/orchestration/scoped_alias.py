"""Resolve only an explicit alias from the pinned synthetic profile."""
from hashlib import sha256
from typing import Literal

from pydantic import create_model

from .intent import ENTITY
from .local_json import LocalJSON, ModelFailure
from .models import Strict


def plan_with_alias(goal, profile, *, privacy_required, planner):
    matches = [label for label in profile.case_aliases if label in goal]
    if not matches:
        return planner(goal, snapshot=profile.snapshot, expected_digest=profile.model_digest,
                       privacy_required=privacy_required)
    digest = sha256(goal.encode()).hexdigest()
    if len(matches) != 1 or goal.count(matches[0]) != 1 or ENTITY.search(goal):
        return {"status": "CLARIFY", "plan": None, "goal_sha256": digest,
                "source": "DETERMINISTIC_PREFLIGHT", "events": [],
                "coverage": {"status": "CLARIFY", "reason_codes": ["ALIAS_AMBIGUOUS"], "executable": False}}
    schema = create_model("PinnedAliasProposal", __base__=Strict,
                          label=(Literal[tuple(profile.case_aliases)], ...))
    caller = LocalJSON({"qwen3:4b": profile.model_digest}, timeout=12, num_predict=128)
    try:
        proposal = caller.invoke("qwen3:4b", schema, {"request": goal, "labels": list(profile.case_aliases)},
            "Select the exact label explicitly written in the request. Return only the schema. /no_think")
    except ModelFailure:
        proposal = None
    if proposal is None or proposal.label != matches[0]:
        return {"status": "CLARIFY", "plan": None, "goal_sha256": digest, "source": "REAL_LOCAL_QWEN",
                "events": caller.events,
                "coverage": {"status": "CLARIFY", "reason_codes": ["ALIAS_UNVERIFIED"], "executable": False}}
    # Resolution only supplies an entity identifier. Task evidence and PDP still
    # independently check that this authenticated subject may access it.
    canonical_goal = goal.replace(proposal.label, profile.case_aliases[proposal.label], 1)
    result = planner(canonical_goal, snapshot=profile.snapshot, expected_digest=profile.model_digest,
                     privacy_required=privacy_required)
    return {**result, "goal_sha256": digest, "events": caller.events + result.get("events", [])}
