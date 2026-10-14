import numpy as np
import pytest
torch = pytest.importorskip("torch", reason="Install requirements-engagement.txt for research-runtime tests")

from ai_services.engagement_facial_temporal import FacialEncoder, OrdinalEvidence, feature_statistics, supervised_contrastive
from scripts.engagement_facial_features import FRAMES, NAMES, REQUIRED, read_csv, sequences


def rows():
    result = []
    for index in range(FRAMES):
        row = {name: '0' for name in REQUIRED}
        row.update(timestamp=str(index * 8.8 / (FRAMES - 1)), confidence='0.95', success='1')
        for landmark in range(36, 68):
            row[f'x_{landmark}'] = str(landmark)
            row[f'y_{landmark}'] = str(landmark % 3)
        result.append(row)
    return result


def test_feature_schema_and_missing_tracking_do_not_invent_measurements():
    data = rows()
    data[15]['success'] = '0'
    features, quality = sequences(data)
    assert features.shape == (64, 52) and len(NAMES) == 52
    assert np.isfinite(features).all()
    assert features[15, -1] == 0 and np.all(features[15, :50] == 0)
    assert np.all(features[16, 25:50] == 0)  # no derivative across tracking gap
    assert quality['distinct_frames'] == 64


def test_bad_timestamps_missing_columns_and_short_windows_fail():
    data = rows()
    data[2]['timestamp'] = data[1]['timestamp']
    with pytest.raises(ValueError, match='timestamps'):
        sequences(data)
    with pytest.raises(ValueError, match='columns'):
        read_csv(b'timestamp,success\n0,1\n')
    with pytest.raises(ValueError, match='short'):
        sequences([{**row, 'timestamp': str(index * .01)} for index, row in enumerate(rows())])


def test_initial_ordinal_evidence_reproduces_baseline_and_no_tracking_falls_back():
    torch.manual_seed(42)
    model = OrdinalEvidence(torch.tensor([.01, .04, .5, .45]), torch.zeros(512), torch.ones(512)).eval()
    baseline = torch.randn(5, 4)
    facial, spatial = torch.randn(5, 128), torch.randn(5, 512)
    output, cumulative = model(facial, spatial, baseline, torch.ones(5))
    assert torch.allclose(output, baseline, atol=2e-6, rtol=1e-5)
    assert torch.all(cumulative[:, :-1] > cumulative[:, 1:])
    with torch.no_grad():
        model.score[-1].weight.fill_(.1)
    output, _ = model(facial, spatial, baseline, torch.zeros(5))
    assert torch.equal(output, baseline)


def test_encoder_ignores_invalid_measurements_and_contrastive_gradient_is_finite():
    torch.manual_seed(4)
    data = torch.randn(8, 64, 52)
    data[:, :, -2:] = 1
    mean, std = feature_statistics(data)
    encoder = FacialEncoder(mean, std).eval()
    empty = data.clone()
    empty[:, :, -1] = 0
    empty2 = empty.clone()
    empty2[:, :, :50] = 9999
    assert torch.equal(encoder.representation(empty), encoder.representation(empty2))
    loss = supervised_contrastive(encoder(data), torch.arange(4).repeat(2))
    loss.backward()
    assert torch.isfinite(loss) and all(parameter.grad is None or torch.isfinite(parameter.grad).all() for parameter in encoder.parameters())


@pytest.mark.skipif(not torch.cuda.is_available(), reason='CUDA integration check')
def test_cuda_two_stage_checkpoint_and_completed_run_reuse(tmp_path, monkeypatch):
    from scripts import train_engagement_facial_study as study
    from scripts.model_quality import classification_metrics
    monkeypatch.setattr(study, 'OUTPUT', tmp_path / 'study')
    monkeypatch.setattr(study, 'CACHE', tmp_path)
    monkeypatch.setattr(study, 'PRETRAIN_EPOCHS', 1)
    monkeypatch.setattr(study, 'STEPS', 1)
    monkeypatch.setattr(study, 'HEAD_EPOCHS', 1)
    monkeypatch.setattr(study, 'BATCH', 8)
    study.OUTPUT.mkdir()
    torch.manual_seed(9)
    facial = torch.randn(8, 64, 52, device='cuda')
    facial[:, :, -2:] = 1
    labels = torch.arange(4, device='cuda').repeat(2)
    spatial = torch.randn(8, 512, device='cuda')
    logits = torch.randn(8, 4, device='cuda')
    ids = np.asarray([f'synthetic-{i}' for i in range(8)])
    np.savez_compressed(tmp_path / 'validation.npz', clip_ids=ids)
    baseline = classification_metrics(labels.cpu().numpy(), logits.cpu().numpy())
    data = (facial, labels, facial, labels, facial, labels, spatial, logits, spatial, logits)
    completed = study.run_trial('daisee-only', 42, data, baseline)
    checkpoint = study.OUTPUT / 'daisee-only-seed42/best.pt'
    modified = checkpoint.stat().st_mtime_ns
    assert completed['representation_epochs'] == completed['evidence_epochs'] == 1
    saved = torch.load(checkpoint, weights_only=True, map_location='cpu')
    assert set(saved) == {'encoder', 'head'}
    assert study.run_trial('daisee-only', 42, data, baseline) == completed
    assert checkpoint.stat().st_mtime_ns == modified
    with np.load(study.OUTPUT / 'daisee-only-seed42/validation-predictions.npz') as predictions:
        assert predictions['clip_ids'].tolist() == ids.tolist()
        assert np.isfinite(predictions['logits']).all()
