"""Predeclared full-dataset visual/geometry ablation, selected on validation only."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch import nn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.model_quality import classification_metrics

CACHE=ROOT/"data/cache/engagement/sequence-v3-16"
OUT=ROOT/"data/models/engagement/sequence-prior-candidate-20261014"
TRIALS=[{"view":"body","ordinal":False,"contrastive":0.},
        {"view":"visual","ordinal":False,"contrastive":0.},
        {"view":"fusion","ordinal":True,"contrastive":0.},
        {"view":"fusion","ordinal":True,"contrastive":.03}]


def features(stored,view):
    visual=stored["features"].astype(np.float32)
    if view=="body":
        return visual[:,:,:576]
    if view=="visual":
        return visual
    geometry=stored["geometry"].astype(np.float32)
    delta=np.diff(geometry,axis=1,prepend=geometry[:,:1])
    return np.concatenate([visual,geometry,delta],axis=-1)


class SequenceModel(nn.Module):
    def __init__(self,dimension,ordinal):
        super().__init__()
        self.ordinal=ordinal
        self.register_buffer("mean",torch.zeros(dimension))
        self.register_buffer("std",torch.ones(dimension))
        self.project=nn.Sequential(nn.Linear(dimension,128),nn.LayerNorm(128),nn.GELU(),nn.Dropout(.4))
        self.temporal=nn.GRU(128,64,batch_first=True,bidirectional=True)
        self.attention=nn.Linear(128,1)
        self.dropout=nn.Dropout(.5)
        self.head=nn.Linear(256,1 if ordinal else 4)
        self.cut_start=nn.Parameter(torch.tensor(-1.))
        self.cut_gaps=nn.Parameter(torch.zeros(2))

    def representation(self,x):
        projected=self.project(((x-self.mean)/self.std).clamp(-8,8))
        sequence,_=self.temporal(projected)
        attention=torch.softmax(self.attention(sequence),dim=1)
        return torch.cat([(sequence*attention).sum(1),sequence.mean(1)],dim=1)

    @torch.no_grad()
    def initialize_ordinal(self,prior):
        if not self.ordinal:
            return
        cdf=prior.cumsum(0)[:-1].clamp(1e-5,1-1e-5)
        cuts=torch.logit(cdf)
        self.cut_start.copy_(cuts[0])
        self.cut_gaps.copy_(torch.log(torch.expm1(cuts.diff())))
        self.head.weight.zero_()
        self.head.bias.zero_()

    def forward(self,x):
        z=self.representation(x)
        scores=self.head(self.dropout(z))
        if self.ordinal:
            cuts=torch.cat([self.cut_start.view(1),self.cut_start+torch.cumsum(nn.functional.softplus(self.cut_gaps),0)])
            above=torch.sigmoid(scores-cuts)
            probs=torch.cat([1-above[:,:1],above[:,:-1]-above[:,1:],above[:,-1:]],dim=1)
            scores=probs.clamp_min(1e-7).log()
        return scores,z


def contrastive_loss(z,y):
    z=nn.functional.normalize(z,dim=1)
    mask=~torch.eye(len(y),dtype=torch.bool,device=z.device)
    scores=(z@z.T)/.15
    scores=scores.masked_fill(~mask,-1e4)
    positive=(y[:,None]==y[None,:]) & mask
    valid=positive.sum(1)>0
    log_probability=scores-torch.logsumexp(scores,dim=1,keepdim=True)
    per_row=-(log_probability*positive).sum(1)/positive.sum(1).clamp_min(1)
    return per_row[valid].mean() if valid.any() else z.sum()*0


@torch.inference_mode()
def evaluate(model,x,y):
    model.eval()
    logits=torch.cat([model(batch)[0].cpu() for batch in x.split(128)]).numpy()
    return classification_metrics(y,logits),logits


def main():
    if (OUT/"report.json").exists():
        raise SystemExit("Completed test evaluation is locked; use a new protocol for further experiments")
    OUT.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(4)
    torch.backends.cudnn.benchmark=True
    train=np.load(CACHE/"train.npz")
    validation=np.load(CACHE/"validation.npz")
    assert not (set(train["subjects"]) & set(validation["subjects"]))
    labels=torch.tensor(train["labels"],device="cuda",dtype=torch.long)
    counts=torch.bincount(labels,minlength=4).float()
    weights=(counts.mean()/counts).pow(.25).clamp(.3,3.)
    weights/=weights.mean()
    best=None
    history=[]
    started=time.perf_counter()
    (OUT/"protocol.json").write_text(json.dumps({"trials":TRIALS,"seed":20261014,"max_epochs":35,"patience":6,
        "selection":"0.6 validation accuracy + 0.4 macro-F1","split":"Official participants, complete labelled AVI+MP4",
        "test_labels_used_for_selection":False},indent=2))
    for number,trial in enumerate(TRIALS):
        torch.manual_seed(20261014)
        x=torch.tensor(features(train,trial["view"]),device="cuda")
        vx=torch.tensor(features(validation,trial["view"]),device="cuda")
        model=SequenceModel(x.shape[-1],trial["ordinal"]).cuda()
        model.initialize_ordinal(counts/counts.sum())
        model.mean.copy_(x.mean((0,1)))
        model.std.copy_(x.std((0,1)).clamp_min(.03))
        optimizer=torch.optim.AdamW(model.parameters(),lr=.0003,weight_decay=.02)
        trial_best=-1.
        stale=0
        for epoch in range(1,36):
            model.train()
            losses=[]
            for indices in torch.randperm(len(labels),device="cuda").split(128):
                optimizer.zero_grad(set_to_none=True)
                batch=x[indices]
                # Small feature noise, training only.
                if trial["contrastive"]:
                    batch=batch+torch.randn_like(batch)*model.std*.015
                logits,z=model(batch)
                loss=nn.functional.cross_entropy(logits,labels[indices],weight=weights)
                if trial["contrastive"]:
                    loss=loss+trial["contrastive"]*contrastive_loss(z,labels[indices])
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(),2.)
                optimizer.step()
                losses.append(float(loss.detach()))
            metrics,_=evaluate(model,vx,validation["labels"])
            score=.6*metrics["accuracy"]+.4*metrics["macro_f1"]
            record={"trial":number,"epoch":epoch,"loss":float(np.mean(losses)),"validation":metrics}
            history.append(record)
            print(f"trial={number} epoch={epoch} accuracy={metrics['accuracy']:.4f} macro_f1={metrics['macro_f1']:.4f}",flush=True)
            if score>trial_best:
                trial_best=score
                stale=0
            else:
                stale+=1
            if best is None or score>best[0]:
                best=(score,{k:v.detach().cpu().clone() for k,v in model.state_dict().items()},trial,record,x.shape[-1])
            if stale>=6:
                break
        del x,vx,model,optimizer
        torch.cuda.empty_cache()
    (OUT/"selection.json").write_text(json.dumps(history,indent=2))
    # Freeze selection before accessing test labels.
    torch.save({"state":best[1],"trial":best[2],"dimension":best[4]},OUT/"model.pt")
    reference=json.loads((ROOT/"data/models/engagement/quality-candidate-20261013/report.json").read_text())["baseline_validation"]
    selected_metrics=best[3]["validation"]
    if selected_metrics["accuracy"]<=reference["accuracy"] or selected_metrics["macro_f1"]<=reference["macro_f1"]:
        report={"selected":best[2],"validation":best[3],"baseline_validation":reference,
                "test_evaluated":False,"promoted":False,"reason":"Failed validation accuracy/macro-F1 promotion gate; test set not opened.",
                "seconds":time.perf_counter()-started,"ordinal_initialization":"Training-prior cumulative logits"}
        (OUT/"report.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(report,indent=2),flush=True)
        return
    test=np.load(CACHE/"test.npz")
    assert not (set(test["subjects"]) & (set(train["subjects"])|set(validation["subjects"])))
    model=SequenceModel(best[4],best[2]["ordinal"]).cuda()
    model.load_state_dict(best[1])
    tx=torch.tensor(features(test,best[2]["view"]),device="cuda")
    metrics,logits=evaluate(model,tx,test["labels"])
    np.savez_compressed(OUT/"test-predictions.npz",clip_ids=test["clip_ids"],labels=test["labels"],logits=logits)
    report={"model_version":"daisee-sequence-visual-geometry-0.1.0","generated_at":datetime.now(timezone.utc).isoformat(),
        "selected":best[2],"validation":best[3],"test":metrics,"seconds":time.perf_counter()-started,"promoted":False,
        "split_sizes":{name:len(data["labels"]) for name,data in [("train",train),("validation",validation),("test",test)]},
        "source_hashes":{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in CACHE.glob("*.npz")},
        "limitations":["Full test differs from historical AVI-only subset; compare matched IDs before promotion.",
                        "Four class-0 test clips are insufficient to establish dependable minority recognition."]}
    (OUT/"report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)


if __name__=="__main__":
    main()
