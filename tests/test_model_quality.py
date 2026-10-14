import numpy as np
import pytest


def test_quality_rejects_majority_only_classifier():
    from scripts.model_quality import classification_metrics, engagement_acceptance

    labels = np.array([0, 1, 2, 2, 3])
    scores = np.tile([0, 0, 8, 0], (len(labels), 1))
    result = classification_metrics(labels, scores)
    assert result["accuracy"] == 0.4
    assert result["per_class_recall"][0] == 0
    assert not engagement_acceptance(result, result, result, result)["promotable"]


def test_quality_checks_four_classes_even_if_one_is_absent():
    from scripts.model_quality import classification_metrics

    result = classification_metrics(np.array([1, 2]), np.array([[0, 3, 1, 0], [0, 0, 3, 0]]))
    assert len(result["confusion_matrix"]) == 4
    assert result["macro_f1"] == 0.5


def test_acceptance_requires_validation_and_test_improvement():
    from scripts.model_quality import engagement_acceptance

    old = {"accuracy": .53, "macro_f1": .3, "majority_accuracy": .51}
    good = {"accuracy": .65, "macro_f1": .4, "majority_accuracy": .51}
    bad = {"accuracy": .52, "macro_f1": .4, "majority_accuracy": .51}
    assert engagement_acceptance(good, old, good, old)["promotable"]
    assert not engagement_acceptance(bad, old, good, old)["promotable"]
    assert not engagement_acceptance(good, old, bad, old)["promotable"]


def test_evaluation_refuses_split_overlap():
    from scripts.model_quality import assert_disjoint

    assert_disjoint({"train": ["a"], "validation": ["b"], "test": ["c"]})
    with pytest.raises(ValueError, match="overlap"):
        assert_disjoint({"train": ["a"], "test": ["a"]})


def test_wilson_interval_does_not_claim_certainty_for_tiny_samples():
    from scripts.model_quality import wilson_interval

    lower, upper = wilson_interval(4, 4)
    assert lower < .6 and upper == pytest.approx(1)
    assert wilson_interval(0, 0) is None


def test_temporal_refinement_freezes_small_batch_normalization():
    torch = pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    pytest.importorskip("cv2")
    from scripts.refine_engagement import freeze_normalization

    model = torch.nn.Sequential(torch.nn.BatchNorm3d(3), torch.nn.Conv3d(3, 4, 1))
    model.train()
    freeze_normalization(model)
    assert not model[0].training
    assert all(not p.requires_grad for p in model[0].parameters())
    assert model[1].weight.requires_grad


def test_rank_fusion_combines_both_evidence_sources():
    from ai_services.retrieval_quality import reciprocal_rank_fusion

    fused = reciprocal_rank_fusion([[0, 1, 2], [2, 1, 0]], constant=60)
    assert set(fused) == {0, 1, 2}
    assert fused[0] in (0, 2)
    assert reciprocal_rank_fusion([[3], [3]]) == [3]


def test_temporal_candidate_preserves_four_level_output():
    torch = pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    from ai_services.engagement_tcn import EngagementTCN

    model = EngagementTCN().eval()
    with torch.inference_mode():
        logits = model.from_features(torch.randn(2, 8, 1152))
    assert logits.shape == (2, 4)
    assert torch.isfinite(logits).all()


def test_lexical_index_does_not_fuse_zero_match_documents():
    from ai_services.retrieval_quality import LexicalIndex

    index = LexicalIndex([{"chunk_id":1,"text":"RANSAC estimates homography using inliers."},
                          {"chunk_id":2,"text":"Photosynthesis converts sunlight into chemical energy."}])
    assert index.rank("homography RANSAC")[0][0] == 1
    assert index.rank("nonexistenttoken") == []
