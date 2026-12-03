import pytest
from app.imaging_benchmark import evaluate_detection, validation_gate
from app.recist_research import Lesion, assess_recist_candidate, assess_longitudinal_series
from app.lesion_measurement import diameter_mm
from app.lesion_registry_research import ResearchLesionRegistry


def test_synthetic_detection_metrics():
    rows = [{"patient_id":"synthetic-p1","synthetic":True,
             "truth_ids":["A","B"],"predicted_ids":["A","C"]}]
    result = evaluate_detection(rows)
    assert (result["tp"],result["fp"],result["fn"]) == (1,1,1)
    assert result["f1"] == pytest.approx(.5)
    assert not result["clinical_use_authorized"]


def test_real_patient_metrics_rejected():
    with pytest.raises(ValueError):
        evaluate_detection([{"patient_id":"patient-1","synthetic":False,
                             "truth_ids":[],"predicted_ids":[]}])


def test_clinical_evidence_gate_never_autopromotes():
    assert validation_gate({})["status"] == "BLOCKED"
    fully_evidenced = {k:True for k in validation_gate({})["missing_evidence"]}
    assert validation_gate(fully_evidenced)["status"] == "REQUIRES_HUMAN_APPROVAL"
    assert validation_gate(fully_evidenced)["clinical_use_authorized"] is False


def test_geometry_in_physical_mm_and_rejects_bad_spacing():
    assert diameter_mm((0,0,0),(3,4,0),(2,2,1)) == 10
    with pytest.raises(ValueError):
        diameter_mm((0,0,0),(3,4,0),(0,2,1))


def test_recist_candidates_pr_pd_and_new_lesion():
    base = [Lesion("a","lung",False,20.,14.)]
    common = dict(nadir_sum_mm=20,non_target="NONE",
                  unequivocal_new_lesion=False,baseline_reviewed=True,
                  followup_reviewed=True)
    assert assess_recist_candidate(base, **common)["overall_candidate"] == "PR"
    assert assess_recist_candidate([Lesion("a","lung",False,20.,30.)], **common)["overall_candidate"] == "PD"
    assert assess_recist_candidate(base, **{**common,"unequivocal_new_lesion":True})["overall_candidate"] == "PD"


def test_recist_missing_measurements_require_ne():
    result = assess_recist_candidate([Lesion("a","lung",False,20.,None,"NOT_ASSESSED")],
                       nadir_sum_mm=20,non_target="NONE",
                       unequivocal_new_lesion=False,
                       baseline_reviewed=True,followup_reviewed=True)
    assert result["overall_candidate"] == "NE"


def test_registry_persists_and_prevents_cross_patient_mix(tmp_path):
    path = tmp_path/"lesions.sqlite3"
    reg = ResearchLesionRegistry(path)
    reg.register_lesion(tenant="synthetic-t",patient="synthetic-p",lesion_id="L1",
                        organ="lung",is_node=False)
    digest = reg.record_review(tenant="synthetic-t",patient="synthetic-p",lesion_id="L1",
                              study_id="S1",day=0,axis_mm=20,status="PRESENT",
                              mask_sha256="a"*64,reviewer="synthetic-reviewer")
    assert len(digest) == 64
    assert ResearchLesionRegistry(path).timeline(tenant="synthetic-t",patient="synthetic-p")[0]["evidence_sha256"] == digest
    assert reg.timeline(tenant="synthetic-t",patient="synthetic-other") == []
    with pytest.raises(Exception):
        reg.record_review(tenant="synthetic-t",patient="synthetic-p",lesion_id="L1",
                          study_id="S1",day=0,axis_mm=21,status="PRESENT",
                          mask_sha256="a"*64,reviewer="synthetic-reviewer")


def test_longitudinal_response_uses_nadir_and_ignores_post_progression_for_best():
    base = Lesion("a", "lung", False, 20., 20.)
    def visit(day, diameter):
        return {"day": day, "reviewed": True,
                "non_target": "NONE", "unequivocal_new_lesion": False,
                "targets": [Lesion("a", "lung", False, 20., diameter)]}
    result = assess_longitudinal_series([base], [visit(30,14.), visit(80,30.), visit(110,10.)])
    assert result["timepoints"][0]["overall_candidate"] == "PR"
    assert result["timepoints"][1]["overall_candidate"] == "PD"
    assert result["timepoints"][2]["post_first_progression"] is True
    assert result["best_overall_candidate"] == "PR"


def test_longitudinal_confirmation_required():
    base = Lesion("a", "lung", False, 20., 20.)
    def visit(day):
        return {"day":day,"reviewed":True,"non_target":"NONE",
                "targets":[Lesion("a","lung",False,20.,14.)]}
    first = assess_longitudinal_series([base],[visit(20)],confirmation_required=True)
    assert first["best_overall_candidate"] == "NE"
    confirmed = assess_longitudinal_series([base],[visit(20),visit(55)],confirmation_required=True)
    assert confirmed["best_overall_candidate"] == "PR"
