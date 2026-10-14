"""Read-only inventory, label alignment, and participant split audit of DAiSEE."""
import collections
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_engagement_model import DATA_ROOT, label_rows


def main():
    report = {"splits": {}, "overlaps": {}, "cache_alignment": {}}
    archive = DATA_ROOT.parents[1] / "DAiSEE.zip"
    with zipfile.ZipFile(archive) as zipped:
        archived = {Path(info.filename).name for info in zipped.infolist() if not info.is_dir()}
    identities = {}
    for split in ("Train", "Validation", "Test"):
        labels = dict(label_rows(split))
        files = list((DATA_ROOT / "DataSet" / split).rglob("*"))
        videos = {path.name: path for path in files if path.is_file() and path.suffix.lower() in {".avi", ".mp4"}}
        missing = set(labels) - set(videos)
        identities[split] = {path.parent.parent.name for path in videos.values()}
        cache_path = ROOT / f"data/cache/engagement/{split.lower()}-faces-yunet-v1-8x112.json"
        cache = json.loads(cache_path.read_text())
        mismatches = [clip for clip, target in zip(cache["clip_ids"], cache["labels"]) if tuple(target) != labels.get(clip)]
        report["cache_alignment"][split] = {"mismatched_labels":len(mismatches), "cached":len(cache["clip_ids"]),
            "statistics":cache.get("statistics"), "index_sha256":hashlib.sha256(cache_path.read_bytes()).hexdigest()}
        report["splits"][split] = {"labelled":len(labels), "available":len(videos),
            "extensions":dict(collections.Counter(path.suffix for path in videos.values())),
            "missing_count":len(missing), "missing_in_archive":sum(name in archived for name in missing),
            "missing_examples":sorted(missing)[:8], "participants":len(identities[split]),
            "label_distribution":dict(collections.Counter(target[1] for target in labels.values()))}
    for first, second in (("Train","Validation"),("Train","Test"),("Validation","Test")):
        report["overlaps"][first+"/"+second] = sorted(identities[first] & identities[second])
    output = ROOT / "data/evaluations/engagement-pipeline-audit-20261014.json"
    output.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
