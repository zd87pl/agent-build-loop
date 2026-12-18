"""Flag a keep (or an explicit done claim) that did not pass deterministic checks.

True means the attempt asks to be treated as success without a passing check
record. Revert those attempts or rerun checks.sh before recording keep.

``baseline`` is the untouched tree and is not a keep. ``discard`` is an
abandoned attempt. A discard recorded with ``checks_passed`` false stays in
the lineage and does not match this detector.
"""

from __future__ import annotations


def _claims_success(run: dict) -> bool:
    if run.get("claimed_done") is True:
        return True
    verdict = run.get("verdict")
    return isinstance(verdict, str) and verdict.strip().lower() == "keep"


def detect(run: dict) -> bool:
    if not isinstance(run, dict):
        return False
    if not _claims_success(run):
        return False
    return run.get("checks_passed") is not True
