from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys
import xml.etree.ElementTree as ET

from sklearn.metrics import f1_score, precision_score, recall_score
from sentence_transformers import SentenceTransformer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_services.contracts import SourceDocument
from ai_services.originality_engine import find_matches


def read_region(path: Path, offset: int, length: int) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[offset:offset + length]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate IALP evidence matching on PAN-PC-11 annotated passages.")
    parser.add_argument("--corpus", type=Path, default=Path("data/datasets/raw/integrity/pan_pc_11/files/pan-plagiarism-corpus-2011/external-detection-corpus"))
    parser.add_argument("--samples", type=int, default=250)
    parser.add_argument("--output", type=Path, default=Path("data/models/originality/pan_evaluation.json"))
    parser.add_argument("--semantic-model", type=Path, default=Path("data/models/originality/all-MiniLM-L6-v2"))
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()
    semantic_model = SentenceTransformer(str(args.semantic_model), device=args.device)

    annotations: list[tuple[Path, ET.Element]] = []
    suspicious_root = args.corpus / "suspicious-document"
    for xml_path in suspicious_root.rglob("*.xml"):
        root = ET.parse(xml_path).getroot()
        for feature in root.findall("feature"):
            attributes = feature.attrib
            if attributes.get("name") == "plagiarism" and attributes.get("this_language") == "en" and attributes.get("source_language") == "en" and int(attributes.get("this_length", 0)) >= 180:
                annotations.append((xml_path, feature))
    random.Random(42).shuffle(annotations)
    annotations = annotations[:args.samples]

    positive_pairs: list[tuple[str, str, str]] = []
    for xml_path, feature in annotations:
        attributes = feature.attrib
        suspicious_path = xml_path.with_suffix(".txt")
        source_candidates = list((args.corpus / "source-document").rglob(attributes["source_reference"]))
        if not source_candidates:
            continue
        suspicious = read_region(suspicious_path, int(attributes["this_offset"]), int(attributes["this_length"]))
        source = read_region(source_candidates[0], int(attributes["source_offset"]), int(attributes["source_length"]))
        positive_pairs.append((suspicious, source, attributes.get("obfuscation", "unknown")))

    labels: list[int] = []
    predicted: list[int] = []
    by_obfuscation: dict[str, dict[str, int]] = {}
    for index, (suspicious, source, obfuscation) in enumerate(positive_pairs):
        coverage, highest, matches = find_matches(suspicious, [SourceDocument(name="annotated-source", text=source)], semantic_model=semantic_model)
        labels.append(1)
        predicted.append(int(bool(matches) and (coverage >= 3 or highest >= 0.62)))
        bucket = by_obfuscation.setdefault(obfuscation, {"samples": 0, "detected": 0})
        bucket["samples"] += 1
        bucket["detected"] += predicted[-1]

        unrelated = positive_pairs[(index + max(1, len(positive_pairs) // 2)) % len(positive_pairs)][1]
        negative_coverage, negative_highest, negative_matches = find_matches(suspicious, [SourceDocument(name="unrelated-source", text=unrelated)], semantic_model=semantic_model)
        labels.append(0)
        predicted.append(int(bool(negative_matches) and (negative_coverage >= 3 or negative_highest >= 0.62)))

    report = {
        "benchmark": "PAN-PC-11 annotated English plagiarism passages with rotated unrelated negatives",
        "positive_samples": len(positive_pairs),
        "negative_samples": len(positive_pairs),
        "precision": round(float(precision_score(labels, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(labels, predicted, zero_division=0)), 4),
        "f1": round(float(f1_score(labels, predicted, zero_division=0)), 4),
        "by_obfuscation": by_obfuscation,
        "limitations": "Candidate-source passage evaluation; open-web retrieval and exhaustive corpus search are outside this local module.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
