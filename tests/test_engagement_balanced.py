import pytest
torch = pytest.importorskip("torch", reason="Install requirements-engagement.txt for research-runtime tests")
pytest.importorskip("torchvision")
pytest.importorskip("cv2")
from torch.nn import functional as F

from scripts.train_engagement_balanced import adjusted_loss


def test_uniform_priors_or_zero_tau_reduce_to_cross_entropy():
    logits = torch.tensor([[1., 2., 3., 0.], [0., 2., 0., 1.]])
    targets = torch.tensor([2, 1])
    expected = F.cross_entropy(logits, targets)
    assert torch.allclose(adjusted_loss(logits, targets, [5, 5, 5, 5], 1), expected)
    assert torch.allclose(adjusted_loss(logits, targets, [1, 2, 20, 30], 0), expected)


def test_logit_adjustment_uses_training_prior_with_positive_sign():
    logits = torch.zeros(1, 4, requires_grad=True)
    loss = adjusted_loss(logits, torch.tensor([0]), [1, 1, 49, 49], 1)
    assert torch.allclose(loss, torch.tensor(100.).log())
    loss.backward()
    assert torch.allclose(logits.grad, torch.tensor([[-.99, .01, .49, .49]]), atol=1e-6)


@pytest.mark.parametrize("counts", [[0, 2, 3, 4], [1, 2, 3], [-1, 2, 3, 4]])
def test_invalid_training_class_counts_fail_closed(counts):
    with pytest.raises(ValueError, match="four training classes"):
        adjusted_loss(torch.zeros(1, 4), torch.tensor([0]), counts, 1)
