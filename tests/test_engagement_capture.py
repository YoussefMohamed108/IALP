import pytest
from pydantic import ValidationError

from ai_services.contracts import EngagementRequest


def timed_request(times, frames=8):
    return EngagementRequest(consent=True, image_frames_base64=["placeholder"] * frames,
                             image_frame_timestamps_ms=times)


def test_nine_second_camera_sample_is_accepted():
    value = timed_request([round(index * 8800 / 7) for index in range(8)])
    assert value.image_frame_timestamps_ms[-1] == 8800


@pytest.mark.parametrize("times", [
    [index * 110 for index in range(8)],
    [0, 100, 2500, 3800, 5000, 6300, 7600, 8800],
    [0, 1257, 2514, 3771, 5029, 6286, 7543, float("nan")],
    [0, 1257, 2514, 3771, 5029, 6286, 7543, float("inf")],
    [-1, 1257, 2514, 3771, 5029, 6286, 7543, 8800],
])
def test_short_irregular_or_invalid_samples_are_rejected(times):
    with pytest.raises(ValidationError):
        timed_request(times)


def test_timed_sample_never_silently_pads_missing_frames():
    with pytest.raises(ValidationError, match="exactly eight"):
        timed_request([round(index * 8800 / 7) for index in range(8)], frames=7)


def test_existing_untimed_clients_and_behavior_only_remain_compatible():
    assert EngagementRequest(consent=True, image_frames_base64=["legacy"]).image_frame_timestamps_ms is None
    assert EngagementRequest(consent=True, signals={"active_seconds": 10}).image_frames_base64 is None


def test_job_audit_retains_no_camera_pixels_or_timestamps():
    from app.routers.tools import privacy_safe_input
    stored = privacy_safe_input("engagement-detector", {
        "consent": True, "image_frames_base64": ["private-camera-data"] * 8,
        "image_frame_timestamps_ms": [round(index * 8800 / 7) for index in range(8)],
        "signals": {"active_seconds": 10},
    })
    assert stored["snapshot_provided"] is True
    assert "image_frames_base64" not in stored
    assert "image_frame_timestamps_ms" not in stored
