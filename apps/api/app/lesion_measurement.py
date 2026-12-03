"""Research-only target lesion arithmetic; not an overall RECIST assessment."""
from math import isfinite, dist

def diameter_mm(a, b, spacing):
    if any(len(v) != 3 for v in (a,b,spacing)):
        raise ValueError("Three-dimensional coordinates required")
    if not all(isfinite(x) for v in (a,b,spacing) for x in v) or any(x <= 0 for x in spacing):
        raise ValueError("Invalid geometry")
    return dist([x*s for x,s in zip(a,spacing)], [x*s for x,s in zip(b,spacing)])

def target_response(baseline, nadir, current):
    """Inputs are reviewed sums in mm; excludes new/non-target lesions."""
    if not all(isfinite(x) and x >= 0 for x in (baseline,nadir,current)) or baseline <= 0 or nadir > min(baseline,current):
        raise ValueError("Invalid reviewed target sums")
    change = (current-baseline)/baseline
    if current == 0:
        category = "TARGET_DISAPPEARANCE_REQUIRES_REVIEW"
    elif nadir > 0 and current >= 1.2*nadir and current-nadir >= 5:
        category = "TARGET_PD_CANDIDATE"
    elif nadir == 0:
        category = "REAPPEARANCE_REQUIRES_REVIEW"
    elif change <= -0.30:
        category = "TARGET_PR_CANDIDATE"
    else:
        category = "TARGET_SD_CANDIDATE"
    return {"category":category,"baseline_change_percent":100*change,
            "overall_response":None,"human_review_required":True,
            "clinical_use_authorized":False}
