"""Public ASAP2 essay-score baseline; research candidate, not a general grader.

Same frozen 200 essays as the Qwen audit are excluded from every fit. Validation
selects regularization; test labels never choose it. No protected attributes.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.evaluate_phase1_gpu import pearson


def score(model, texts, labels):
    predicted=np.clip(model.predict(texts),1,6)
    return {"pearson":pearson(predicted.tolist(),labels.tolist()),
            "mae":float(np.mean(abs(predicted-labels))),"samples":len(labels)}


def main():
    out=ROOT/"data/models/grading/asap2-candidate-20261013"
    if (out/"metadata.json").exists():
        raise SystemExit("Completed experiment cannot be retuned against its frozen test")
    out.mkdir(parents=True,exist_ok=True)
    path=ROOT/"data/datasets/raw/grading/asap2/files/ASAP2_train_sourcetexts.csv"
    frame=pd.read_csv(path,usecols=["essay_id","score","full_text","prompt_name"])
    test=frame.sample(n=200,random_state=20261013).copy()
    # Put the original blind evaluation rows first before deduplicating train.
    normalize=lambda value: " ".join(str(value).casefold().split())
    frame["hash"]=frame.full_text.map(lambda value:hashlib.sha256(normalize(value).encode()).hexdigest())
    excluded=set(frame.loc[test.index,"hash"])
    available=frame[~frame.hash.isin(excluded)].drop_duplicates("hash")
    train,val=train_test_split(available,test_size=.2,random_state=47,stratify=available.score)
    def text(rows):
        return ("Assignment: "+rows.prompt_name+"\nEssay: "+rows.full_text).tolist()
    train_text,val_text,test_text=text(train),text(val),text(test)
    features=FeatureUnion([
        ("word",TfidfVectorizer(ngram_range=(1,2),min_df=3,max_features=50000,sublinear_tf=True,dtype=np.float32)),
        ("char",TfidfVectorizer(analyzer="char",ngram_range=(3,5),min_df=3,max_features=50000,sublinear_tf=True,dtype=np.float32)),
    ])
    print(f"Fit essay features: {len(train)} train, {len(val)} validation, {len(test)} frozen test",flush=True)
    x=features.fit_transform(train_text)
    vx=features.transform(val_text)
    best,trials=None,[]
    for alpha in (1.,10.,100.):
        estimator=Ridge(alpha=alpha,solver="lsqr")
        estimator.fit(x,train.score.to_numpy())
        predicted=np.clip(estimator.predict(vx),1,6)
        metric={"pearson":pearson(predicted.tolist(),val.score.tolist()),"mae":float(np.mean(abs(predicted-val.score.to_numpy())))}
        trials.append({"alpha":alpha,"validation":metric})
        print(json.dumps(trials[-1]),flush=True)
        if best is None or metric["pearson"]>best[0]:
            best=(metric["pearson"],estimator,trials[-1])
    (out/"selection.json").write_text(json.dumps(trials,indent=2))
    model=Pipeline([("features",features),("regressor",best[1])])
    metrics=score(model,test_text,test.score.to_numpy())
    joblib.dump(model,out/"model.joblib",compress=3)
    report={"model_version":"asap2-tfidf-ridge-0.1.0","generated_at":datetime.now(timezone.utc).isoformat(),
            "validation":best[2],"test_metrics":metrics,"split_sizes":{"train":len(train),"validation":len(val),"test":len(test)},
            "dataset_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"promoted":False,
            "meets_benchmark_correlation_target":bool(metrics["pearson"]>=.8),
            "limitations":["Seven public school-essay prompts, not arbitrary university rubrics or content accuracy.",
                           "Textual/style correlation does not validate factual grading or unseen assignments.",
                           "Never automatically substitute this candidate into official grading."]}
    (out/"metadata.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)


if __name__=="__main__":
    main()
