from app.indian_imaging_finetuning import plan_indian_finetuning, REQUIRED
from app.independent_imaging_validation import (
    assess_external_validation, wilson_interval, VALIDATION_EVIDENCE,
)


def test_finetuning_gate_blocks_missing_data_and_restricted_weights():
    assert plan_indian_finetuning({})["status"] == "BLOCKED"
    approved = {key: True for key in REQUIRED}
    approved.update(dataset_identifier="indian-site-holdout-v1",
                    source_checkpoint_sha256="a"*64,
                    source_checkpoint_noncommercial=True,
                    trained_on_patient_data_in_repo=False)
    assert plan_indian_finetuning(approved)["status"] == "BLOCKED"
    approved["source_checkpoint_noncommercial"] = False
    assert plan_indian_finetuning(approved)["status"] == "REQUIRES_SEPARATE_HUMAN_APPROVAL"
    assert plan_indian_finetuning(approved)["training_executed"] is False


def test_independent_validation_never_promotes_without_signed_external_evidence():
    assert assess_external_validation({})["status"] == "NO_GO"
    manifest = {key: True for key in VALIDATION_EVIDENCE}
    manifest["synthetic_only"] = False
    result = assess_external_validation(manifest, agreed=37, reviewed=40)
    assert result["status"] == "REQUIRES_INDEPENDENT_COMMITTEE_REVIEW"
    assert result["agreement"] == 37 / 40
    assert result["clinical_use_authorized"] is False


def test_confidence_interval_widens_for_small_samples():
    a = wilson_interval(20,23)
    b = wilson_interval(200,230)
    assert a is not None and b is not None
    assert a[1]-a[0] > b[1]-b[0]
    assert wilson_interval(0,0) is None
