import csv
import pytest


def test_engagement_loader_includes_labelled_mp4_clips(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    pytest.importorskip("cv2")
    from scripts import train_engagement_model as training

    labels = tmp_path / "Labels"
    labels.mkdir()
    with (labels / "TrainLabels.csv").open("w",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["ClipID","Boredom","Engagement","Confusion","Frustration"])
        writer.writerows([["one.avi",0,1,0,0],["two.mp4",0,3,0,0]])
    videos=tmp_path/"DataSet/Train/person/session"
    videos.mkdir(parents=True)
    for filename in ("one.avi","two.mp4","unlabelled.mp4"):
        (videos/filename).touch()
    monkeypatch.setattr(training,"DATA_ROOT",tmp_path)
    rows=training.usable_rows("Train",None,42)
    assert [row[0] for row in rows]==["one.avi","two.mp4"]
    assert rows[1][2][1]==3


def test_dataset_fingerprint_changes_with_inventory_and_labels(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    pytest.importorskip("cv2")
    from scripts.train_engagement_model import cache_fingerprint
    first=tmp_path/"one.avi"
    second=tmp_path/"two.mp4"
    first.touch()
    second.touch()
    rows=[("one.avi",first,(0,1,0,0))]
    assert cache_fingerprint(rows)!=cache_fingerprint(rows+[("two.mp4",second,(0,3,0,0))])
    assert cache_fingerprint(rows)!=cache_fingerprint([("one.avi",first,(0,2,0,0))])


def test_ordinal_initialization_matches_training_priors():
    torch = pytest.importorskip("torch")
    from scripts.train_engagement_sequence_candidate import SequenceModel
    model=SequenceModel(4,True).eval()
    prior=torch.tensor([.01,.04,.49,.46])
    model.initialize_ordinal(prior)
    logits,_=model(torch.zeros(2,16,4))
    assert torch.allclose(logits.softmax(-1)[0],prior,atol=1e-5)
