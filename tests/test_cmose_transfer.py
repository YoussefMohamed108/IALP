import numpy as np
import pytest
torch = pytest.importorskip("torch", reason="Install requirements-engagement.txt for research-runtime tests")
pytest.importorskip("torchvision")
pytest.importorskip("cv2")

from ai_services.engagement_transfer import TransferHead, centroid_loss, class_centroids, train_statistics
from scripts.prepare_cmose_transfer import read_json_unique, validate_record
from scripts.train_engagement_cmose_transfer import transfer_beats_control


def test_initial_target_head_exactly_preserves_baseline():
    torch.manual_seed(2)
    features = torch.randn(20, 512)
    mean, std = train_statistics(features)
    weight, bias = torch.randn(4, 512), torch.randn(4)
    model = TransferHead(mean, std, torch.zeros(1024), torch.ones(1024), weight, bias).eval()
    assert torch.allclose(model(features), model.baseline(features), atol=2e-5, rtol=1e-5)
    assert model(torch.randn(3, 512)).shape == (3, 4)
    assert model.from_source(torch.randn(3, 1024)).shape == (3, 4)


def test_domains_do_not_silently_share_feature_dimensions():
    model = TransferHead(torch.zeros(512), torch.ones(512), torch.zeros(1024), torch.ones(1024),
                         torch.zeros(4, 512), torch.zeros(4))
    with pytest.raises(RuntimeError):
        model(torch.randn(2, 1024))
    with pytest.raises(RuntimeError):
        model.from_source(torch.randn(2, 512))


def test_centroid_alignment_is_label_conditioned_and_handles_absent_batch_classes():
    x = torch.tensor([[1., 2.], [3., 4.], [5., 6.], [7., 8.]])
    labels = torch.arange(4)
    centroids = class_centroids(x, labels)
    assert centroid_loss(x[:2], labels[:2], centroids) == 0
    assert centroid_loss(x[:2] + 1, labels[:2], centroids) == 1
    with pytest.raises(ValueError, match="four"):
        class_centroids(x[:2], labels[:2])


def test_bad_feature_statistics_fail_closed():
    with pytest.raises(ValueError, match="finite"):
        train_statistics(torch.full((2, 512), float('nan')))


def test_cmose_labels_and_split_are_explicit_not_guessed():
    item = {"split": "train", "label": "Highly Disengage", "embeds": np.zeros(1024).tolist()}
    vector, label, group = validate_record("video5_146_person5", item)
    assert vector.shape == (1024,) and label == 0 and group == "video5_person5"
    with pytest.raises(ValueError, match="label"):
        validate_record("video5_146_person5", {**item, "label": "unknown"})
    with pytest.raises(ValueError, match="split"):
        validate_record("video5_146_person5", {**item, "split": "made-up"})


def test_duplicate_json_id_fails_instead_of_silently_replacing(tmp_path):
    path = tmp_path / "duplicated.json"
    path.write_text('{"clip": 1, "clip": 2}', encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        read_json_unique(path)


def test_transfer_must_pass_stability_and_outperform_no_source_control():
    baseline = {"accuracy": .55, "macro_f1": .30}
    control = {"mean_validation": {"accuracy": .57, "macro_f1": .32}}
    candidate = {"stable_gate": True, "mean_validation": {"accuracy": .58, "macro_f1": .33}}
    assert transfer_beats_control(candidate, control, baseline)
    assert not transfer_beats_control({**candidate, "stable_gate": False}, control, baseline)
    assert not transfer_beats_control({**candidate, "mean_validation": control["mean_validation"]}, control, baseline)
    assert not transfer_beats_control({**candidate, "mean_validation": {"accuracy": .59, "macro_f1": .31}}, control, baseline)


def test_empty_source_vectors_are_not_silently_imputed():
    with pytest.raises(ValueError, match="vector"):
        validate_record("video5_146_person5", {"split": "train", "label": "Highly Disengage", "embeds": []})
