import numpy as np
import pytest
torch = pytest.importorskip("torch", reason="Install requirements-engagement.txt for research-runtime tests")
pytest.importorskip("torchvision")
pytest.importorskip("cv2")


def metrics(accuracy=.55, f1=.30, balanced=.30, rare=(0., .1)):
    return {"accuracy": accuracy, "macro_f1": f1, "balanced_accuracy": balanced,
            "per_class_recall": [*rare, .65, .45]}


def test_promotion_rejects_accuracy_gain_with_minority_regression():
    from scripts.train_engagement_backbones import better
    baseline = metrics()
    assert not better(metrics(.65, .29, .35), baseline)
    assert not better(metrics(.65, .35, .29), baseline)
    assert not better(metrics(.65, .35, .35, rare=(0., 0.)), baseline)
    assert not better(baseline, baseline)
    assert better(metrics(.65, .35, .35, rare=(.1, .15)), baseline)


def test_selection_prioritizes_nonregression_over_headline_accuracy():
    from scripts.train_engagement_backbones import selection_key
    baseline = metrics()
    collapsed = metrics(.70, .28, .28, rare=(0., 0.))
    better = metrics(.60, .35, .35)
    assert selection_key(better, baseline) > selection_key(collapsed, baseline)


def test_three_seeds_required_and_single_lucky_run_not_promoted():
    from scripts.train_engagement_backbones import SEEDS, stable_family
    good = metrics(.65, .40, .4)
    runs = [{"seed": seed, "validation": good} for seed in SEEDS]
    assert stable_family(runs, metrics())
    assert not stable_family(runs[:1], metrics())
    assert not stable_family([runs[0]] * 3, metrics())
    runs[1]["validation"] = metrics(.5, .29, .29)
    runs[2]["validation"] = metrics(.5, .29, .29)
    assert not stable_family(runs, metrics())


def test_frame_sampler_requires_sixteen_distinct_positions():
    from scripts.engagement_backbone_data import frame_positions
    positions = frame_positions(300)
    assert len(positions) == len(set(positions)) == 16
    assert all(0 <= p < 300 for p in positions)
    assert np.all(np.diff(positions) > 0)
    with pytest.raises(ValueError, match="distinct"):
        frame_positions(8)


def test_r3d_does_not_duplicate_sixteen_frame_input():
    from ai_services.engagement_video_model import EngagementVideoNet
    class RecordingBackbone(torch.nn.Module):
        def forward(self, value):
            self.shape = value.shape
            return value.mean((2, 3, 4))
    model = EngagementVideoNet(aligned_faces=True)
    model.backbone = RecordingBackbone()
    model.output_bias = torch.zeros(3)
    with torch.inference_mode():
        model(torch.zeros(1, 16, 3, 112, 112))
        assert model.backbone.shape[2] == 16
        model(torch.zeros(1, 8, 3, 112, 112))
        assert model.backbone.shape[2] == 16  # legacy remains compatible


def test_progressive_video_unfreezing_trains_backbone_by_epoch_three():
    from scripts.train_engagement_backbones import set_train_stage
    model = torch.nn.Module()
    model.network = torch.nn.Module()
    model.network.classifier = torch.nn.Linear(4, 4)
    model.network.videomae = torch.nn.Module()
    model.network.videomae.encoder = torch.nn.Module()
    model.network.videomae.encoder.layer = torch.nn.ModuleList([torch.nn.Linear(4, 4) for _ in range(12)])
    spec = {"family": "videomae"}
    set_train_stage(model, spec, 1)
    assert model.network.classifier.weight.requires_grad
    assert not model.network.videomae.encoder.layer[11].weight.requires_grad
    set_train_stage(model, spec, 2)
    assert model.network.videomae.encoder.layer[11].weight.requires_grad
    assert not model.network.videomae.encoder.layer[0].weight.requires_grad
    set_train_stage(model, spec, 3)
    assert model.network.videomae.encoder.layer[0].weight.requires_grad


def test_inventory_rejects_missing_labels_and_participant_leakage(monkeypatch, tmp_path):
    from scripts import engagement_backbone_data as data
    path = tmp_path / "same-person/session/clip.avi"
    row = ("clip.avi", path, (0, 1, 0, 0))
    monkeypatch.setattr(data, "usable_rows", lambda *args: [row])
    monkeypatch.setattr(data, "label_rows", lambda *args: [row, row])
    with pytest.raises(ValueError, match="Missing"):
        data.inventory()
    monkeypatch.setattr(data, "label_rows", lambda *args: [row])
    with pytest.raises(ValueError, match="Participant leakage"):
        data.inventory()


def test_videomae_checkpoint_preserves_query_value_and_zero_key_bias():
    from scripts.train_engagement_backbones import map_videomae_checkpoint
    prefix = "videomae.encoder.layer.0.attention.attention."
    q, v = torch.arange(4).float(), torch.arange(4).float() + 2
    state = {prefix + "q_bias": q, prefix + "v_bias": v, "classifier.weight": torch.ones(400, 4)}
    mapped = map_videomae_checkpoint(state, {prefix + "query.bias": torch.empty(4)})
    assert torch.equal(mapped[prefix + "query.bias"], q)
    assert torch.equal(mapped[prefix + "value.bias"], v)
    assert torch.count_nonzero(mapped[prefix + "key.bias"]) == 0
    assert prefix + "q_bias" not in mapped
    assert "classifier.weight" not in mapped
    assert prefix + "q_bias" in state  # input checkpoint is not mutated


def test_paired_uncertainty_uses_participants_and_rejects_no_change():
    from scripts.train_engagement_backbones import paired_subject_intervals
    labels = np.array([0, 1, 2, 3])
    perfect = np.eye(4)
    wrong = np.roll(perfect, 1, axis=1)
    subjects = ["one", "one", "two", "two"]
    equal = paired_subject_intervals(labels, perfect, perfect, subjects, repeats=100)
    assert equal["participants"] == 2
    assert equal["accuracy_delta_ci95"] == [0., 0.]
    improved = paired_subject_intervals(labels, wrong, perfect, subjects, repeats=100)
    assert improved["accuracy_delta_ci95"] == [1., 1.]
