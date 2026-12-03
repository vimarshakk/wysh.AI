"""Research-only deterministic RECIST 1.1 *candidate* engine.

Inputs are expert-reviewed lesion observations, not model predictions.
No eligibility, confirmation, or clinical-treatment recommendation is inferred.
Reference: Eisenhauer et al. 2009; algorithm independently implemented.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Lesion:
    lesion_id: str
    organ: str
    is_node: bool
    baseline_axis_mm: float
    current_axis_mm: float | None
    status: str = "PRESENT"  # PRESENT / ABSENT / TOO_SMALL / NOT_ASSESSED
    slice_thickness_mm: float = 5.0

    def __post_init__(self):
        if self.status not in {"PRESENT", "ABSENT", "TOO_SMALL", "NOT_ASSESSED"}:
            raise ValueError("Invalid lesion observation status")
        if any(not isfinite(x) or x < 0 for x in (self.baseline_axis_mm,self.slice_thickness_mm)):
            raise ValueError("Invalid baseline geometry")
        if self.slice_thickness_mm <= 0:
            raise ValueError("Invalid CT slice thickness")
        if self.current_axis_mm is not None and (not isfinite(self.current_axis_mm) or self.current_axis_mm < 0):
            raise ValueError("Invalid current axis")

    def current_value(self) -> float | None:
        if self.status == "ABSENT":
            return 0.0
        if self.status == "TOO_SMALL":
            return 5.0
        if self.status == "NOT_ASSESSED":
            return None
        return self.current_axis_mm if self.current_axis_mm is not None and self.current_axis_mm > 0 else None

def validate_targets(lesions: list[Lesion]) -> None:
    if not lesions or len(lesions) > 5:
        raise ValueError("One to five reviewed targets required")
    ids: set[str] = set()
    organ_counts: dict[str, int] = {}
    for lesion in lesions:
        if not lesion.lesion_id or lesion.lesion_id in ids:
            raise ValueError("Duplicate or empty lesion ID")
        ids.add(lesion.lesion_id)
        organ = "lymph_nodes" if lesion.is_node else lesion.organ
        organ_counts[organ] = organ_counts.get(organ, 0) + 1
        min_axis = 15.0 if lesion.is_node else max(10.0, 2*lesion.slice_thickness_mm)
        if lesion.baseline_axis_mm < min_axis:
            raise ValueError("Target below baseline measurability threshold")
    if max(organ_counts.values()) > 2:
        raise ValueError("Maximum two targets per organ")

def assess_recist_candidate(
    lesions: list[Lesion], *, nadir_sum_mm: float,
    non_target: str, unequivocal_new_lesion: bool,
    baseline_reviewed: bool, followup_reviewed: bool,
) -> dict:
    """Returns an unapproved research categorization, never a diagnosis."""
    validate_targets(lesions)
    if non_target not in {"NONE", "CR", "NON_CR_NON_PD", "PD", "NE"}:
        raise ValueError("Invalid non-target judgement")
    baseline = sum(x.baseline_axis_mm for x in lesions)
    if not isfinite(nadir_sum_mm) or nadir_sum_mm < 0 or nadir_sum_mm > baseline:
        raise ValueError("Invalid documented nadir")
    observations = [x.current_value() for x in lesions]
    complete = all(v is not None for v in observations)
    observed_sum = sum(v for v in observations if v is not None)
    progression = ((nadir_sum_mm == 0 and observed_sum >= 5)
                   or (observed_sum >= 1.2*nadir_sum_mm - 1e-9
                       and observed_sum-nadir_sum_mm >= 5-1e-9))
    if progression:
        target = "PD"
    elif not complete:
        target = "NE"
    elif all((x.status == "ABSENT" if not x.is_node else
              x.status == "ABSENT" or (x.current_value() or 0) < 10)
             for x in lesions):
        target = "CR"
    elif observed_sum <= .7 * baseline + 1e-9:
        target = "PR"
    else:
        target = "SD"
    if unequivocal_new_lesion or non_target == "PD" or target == "PD":
        overall = "PD"
    elif target == "NE" or non_target == "NE":
        overall = "NE"
    elif target == "CR":
        overall = "CR" if non_target in {"NONE", "CR"} else "PR"
    else:
        overall = target
    if not baseline_reviewed or not followup_reviewed:
        overall = "NE"
    return {
        "schema_version": "wysh-recist-research-v1",
        "target": target, "non_target": non_target,
        "new_lesion": unequivocal_new_lesion, "overall_candidate": overall,
        "baseline_sum_mm": baseline,
        "followup_sum_mm": observed_sum if complete else None,
        "nadir_sum_mm": nadir_sum_mm,
        "change_baseline_percent": (100*(observed_sum-baseline)/baseline) if complete else None,
        "complete_measurements": complete,
        "clinical_use_authorized": False,
        "human_review_required": True,
        "research_only": True,
    }
