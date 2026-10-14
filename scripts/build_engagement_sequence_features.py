"""Complete DAiSEE, 16 real frames, face/body embeddings and motion geometry.

Writes a new research cache only. Each split retains its official participants.
YuNet landmarks are geometry proxies, not calibrated gaze measurements.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
import time

import cv2
import numpy as np
import torch
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.train_engagement_model import usable_rows
from scripts.build_engagement_face_cache import MODEL, REFERENCE

CACHE=ROOT/"data/cache/engagement/sequence-v3-16"
LOCAL=threading.local()
GEOMETRY_SIZE=20


def decode(row):
    clip_id,path,target=row
    if not hasattr(LOCAL,"detector"):
        LOCAL.detector=cv2.FaceDetectorYN.create(str(MODEL),"",(320,240),.6,.3,5000)
    capture=cv2.VideoCapture(str(path))
    bodies,faces,geometry=[],[],[]
    try:
        count=int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        positions=np.linspace(count*.06,max(count*.94-1,0),16).astype(int)
        if len(set(positions))<16:
            raise ValueError(f"Too few distinct frames: {clip_id}")
        for position in positions:
            capture.set(cv2.CAP_PROP_POS_FRAMES,int(position))
            ok,image=capture.read()
            if not ok:
                raise ValueError(f"Decode failed: {clip_id}:{position}")
            height,width=image.shape[:2]
            small=cv2.resize(image,(320,max(1,round(height*320/width))))
            sh,sw=small.shape[:2]
            LOCAL.detector.setInputSize((sw,sh))
            detected=LOCAL.detector.detect(small)[1]
            body=cv2.resize(small[:int(sh*.90),int(sw*.1):int(sw*.9)],(112,112))
            face_image=body
            g=np.zeros(GEOMETRY_SIZE,dtype=np.float32)
            if detected is not None and len(detected):
                face=max(detected,key=lambda value:float(value[2]*value[3]))
                points=face[4:14].reshape(5,2)
                transform,_=cv2.estimateAffinePartial2D(points,REFERENCE,method=cv2.LMEDS)
                if transform is not None:
                    face_image=cv2.warpAffine(small,transform,(112,112),borderMode=cv2.BORDER_REFLECT)
                eye_mid=points[:2].mean(0)
                mouth_mid=points[3:].mean(0)
                scale=max(float(np.linalg.norm(points[1]-points[0])),1.)
                relative=(points-eye_mid)/scale
                g[:4]=face[:4]/np.array([sw,sh,sw,sh])
                g[4:14]=relative.flatten()
                g[14:18]=[(points[2,0]-eye_mid[0])/scale,(points[2,1]-eye_mid[1])/scale,
                          float(np.arctan2(points[1,1]-points[0,1],points[1,0]-points[0,0])),
                          float(np.linalg.norm(mouth_mid-eye_mid))/scale]
                g[18:]=[float(face[-1]),1.]
            bodies.append(cv2.cvtColor(body,cv2.COLOR_BGR2RGB))
            faces.append(cv2.cvtColor(face_image,cv2.COLOR_BGR2RGB))
            geometry.append(g)
        return clip_id,np.array(bodies),np.array(faces),np.array(geometry),target
    finally:
        capture.release()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,default=6)
    args=parser.parse_args()
    if not torch.cuda.is_available():
        raise SystemExit("CUDA required")
    cv2.setNumThreads(1)
    torch.set_num_threads(4)
    CACHE.mkdir(parents=True,exist_ok=True)
    encoder=mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.DEFAULT).features.cuda().eval()
    mean=torch.tensor([.485,.456,.406],device="cuda").view(1,3,1,1)
    std=torch.tensor([.229,.224,.225],device="cuda").view(1,3,1,1)
    for split in ("Train","Validation","Test"):
        path=CACHE/f"{split.lower()}.npz"
        rows=usable_rows(split,None,42)
        if path.exists():
            with np.load(path) as saved:
                if (saved["clip_ids"].tolist()!=[row[0] for row in rows]
                        or saved["labels"].tolist()!=[row[2][1] for row in rows]):
                    raise RuntimeError(f"Stale research cache: {path}. Preserve it and use a new versioned cache directory.")
            print(f"Reuse {path.name}",flush=True)
            continue
        encoded,geometry,labels,ids,subjects=[],[],[],[],[]
        started=time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool,torch.inference_mode():
            for offset in range(0,len(rows),24):
                batch=list(pool.map(decode,rows[offset:offset+24]))
                pixels=np.concatenate([np.concatenate([row[1],row[2]],axis=0) for row in batch])
                embeddings=[]
                for part in np.array_split(pixels,max(1,(len(pixels)+127)//128)):
                    tensor=torch.as_tensor(part,device="cuda").permute(0,3,1,2).float()/255
                    with torch.autocast("cuda",dtype=torch.bfloat16):
                        embeddings.append(encoder((tensor-mean)/std).mean((2,3)).float().cpu().numpy())
                values=np.concatenate(embeddings).reshape(len(batch),32,576)
                encoded.append(np.concatenate([values[:,:16],values[:,16:]],axis=-1).astype(np.float16))
                geometry.extend(row[3] for row in batch)
                labels.extend(row[4][1] for row in batch)
                ids.extend(row[0] for row in batch)
                subjects.extend(row[1].parent.parent.name for row in rows[offset:offset+24])
                completed=min(offset+24,len(rows))
                if completed%240==0 or completed==len(rows):
                    print(f"{split}: {completed}/{len(rows)} clips, {time.perf_counter()-started:.1f}s",flush=True)
        np.savez_compressed(path,features=np.concatenate(encoded),geometry=np.array(geometry),labels=np.array(labels),
                            clip_ids=np.array(ids),subjects=np.array(subjects))
        (path.with_suffix(".json")).write_text(json.dumps({"split":split,"clips":len(ids),"frames":16,
            "unique_frames":True,"seconds":time.perf_counter()-started,"face_detection_rate":float(np.array(geometry)[:,:,-1].mean()),
            "geometry":"YuNet face location/landmark motion proxies; not calibrated gaze","encoder":"ImageNet MobileNetV3 small"},indent=2))


if __name__=="__main__":
    main()
