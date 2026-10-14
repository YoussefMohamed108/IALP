"""Compare the locked candidate and deployed model on exactly the same clips."""
import json
from pathlib import Path
import sys
import numpy as np
import torch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.improve_engagement_head import features
from scripts.model_quality import classification_metrics
from ai_services.engagement_video_model import EngagementVideoNet

def main():
    torch.set_num_threads(4)
    device=torch.device("cuda")
    model=EngagementVideoNet(aligned_faces=True).to(device).eval()
    model.load_state_dict(torch.load(ROOT/"data/models/engagement/model.pt",map_location="cpu",weights_only=True))
    _,labels,baseline,ids=features(model,"test",device,legacy=True)
    directory=ROOT/"data/models/engagement/sequence-candidate-20261014"
    stored=np.load(directory/"test-predictions.npz")
    indices={str(clip):i for i,clip in enumerate(stored["clip_ids"])}
    chosen=[indices[str(clip)] for clip in ids]
    assert np.array_equal(labels,stored["labels"][chosen])
    report={"split":"Historical test subset; identical IDs for both models","clips":len(ids),
            "baseline":classification_metrics(labels,baseline),
            "candidate":classification_metrics(labels,stored["logits"][chosen]),"promoted":False}
    (directory/"matched-comparison.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
