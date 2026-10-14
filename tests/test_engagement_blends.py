import numpy as np
import pytest
from scipy.special import softmax

pytest.importorskip("torch", reason="Install requirements-engagement.txt for research-runtime tests")
pytest.importorskip("torchvision")
pytest.importorskip("cv2")

from scripts.evaluate_engagement_blends import mix_log_probabilities


def test_probability_pooling_is_not_average_of_uncalibrated_logits():
    old = np.array([[100., 102., 103., 100.]])
    new = np.array([[-1., -2., 4., 0.]])
    mixed = mix_log_probabilities(old, new, .25)
    assert np.allclose(np.exp(mixed), .75 * softmax(old, axis=1) + .25 * softmax(new, axis=1))
    assert np.allclose(softmax(mixed, axis=1).sum(1), 1.)


def test_probability_pooling_is_stable_with_extreme_logits():
    old = np.array([[10000., -10000., 0., 0.]])
    mixed = mix_log_probabilities(old, -old, .5)
    assert np.isfinite(mixed).all()
    assert np.exp(mixed)[0, 0] == pytest.approx(.5)
    assert np.exp(mixed)[0, 1] == pytest.approx(.5)


def test_mismatched_or_nonfinite_inputs_rejected():
    with pytest.raises(ValueError, match="matched"):
        mix_log_probabilities(np.zeros((1, 4)), np.zeros((2, 4)), .5)
    with pytest.raises(ValueError, match="Invalid"):
        mix_log_probabilities(np.full((1, 4), np.nan), np.zeros((1, 4)), .5)
    with pytest.raises(ValueError, match="Invalid"):
        mix_log_probabilities(np.zeros((1, 4)), np.zeros((1, 4)), 1.)
