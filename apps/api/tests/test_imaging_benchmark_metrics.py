import pytest
from app.imaging_benchmark_metrics import (
    dice_score, target_registration_error_mm,
    diameter_mae_mm, response_agreement, segmentation_calibration_note,
)


def test_dice_and_empty_mask_behavior():
    assert dice_score({1,2,3},{2,3,4}) == pytest.approx(2/3)
    assert dice_score(set(),set()) == 1
    with pytest.raises(ValueError):
        dice_score({-1},{1})


def test_registration_landmark_tre_in_mm():
    assert target_registration_error_mm([((0,0,0),(3,4,0))]) == 5
    with pytest.raises(ValueError):
        target_registration_error_mm([])


def test_measurement_mae_and_response_agreement():
    assert diameter_mae_mm([(20,18),(10,14)]) == 3
    result = response_agreement([("PD","SD"),("SD","PD"),("PR","PR")])
    assert result["agreement"] == pytest.approx(1/3)
    assert (result["missed_pd"],result["false_pd"]) == (1,1)
    assert result["clinical_use_authorized"] is False
    assert segmentation_calibration_note()["hd95_status"] == "NOT_COMPUTED"
