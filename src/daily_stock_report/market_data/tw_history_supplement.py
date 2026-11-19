"""Plan additional raw quotes before recent Taiwan venue admission dates.

Admission to a current venue does not establish a stock's original IPO date.
This module selects candidates needing earlier quote evidence; it does not
change listing metadata, infer IPO dates or attest to source completeness.
"""

from copy import deepcopy
from datetime import date
import hashlib
import json

from .tw_verification_fetch import requests_for


def build_supplement_plan(original_plan):
    """Return an independent, checksummed v2 price plan, or None if unneeded."""
    if not isinstance(original_plan, dict) or original_plan.get("schema") != "tw-source-candidate-plan-v1":
        raise ValueError("Supplement requires an original Taiwan v1 source plan")
    requests_for(original_plan, "prices")
    start = date.fromisoformat(original_plan["calendar"][0])
    selected = [
        deepcopy(stock)
        for stock in original_plan["universe"]
        if date.fromisoformat(stock["listed_on"]) > start
    ]
    if not selected:
        return None
    result = deepcopy(original_plan)
    result.pop("plan_sha256")
    result.update(
        schema="tw-source-candidate-plan-v2",
        parent_plan_sha256=original_plan["plan_sha256"],
        universe=sorted(selected, key=lambda stock: stock["symbol"]),
    )
    for stock in result["universe"]:
        stock["history_query_from"] = start.isoformat()
    result["plan_sha256"] = hashlib.sha256(
        json.dumps(result, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    return result
