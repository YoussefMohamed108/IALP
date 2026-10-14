"""Equivalent selected-column C parsing for the approved source preparation.

The common measurement transform and exclusion rules are unchanged. Compare
four original training CSVs with the standard parser before using this reader.
"""
import csv
import io
import zipfile

import numpy as np
import pandas as pd

from scripts import prepare_engagement_facial_sequences as preparation
from scripts.engagement_facial_features import REQUIRED, read_csv, sequences
from scripts.engagement_backbone_data import ROOT, save_json, sha256


def fast_reader(blob):
    header = next(csv.reader(io.StringIO(blob.decode("utf-8-sig"))), [])
    names = [name.strip() for name in header]
    if len(names) != len(set(names)) or set(REQUIRED) - set(names):
        raise ValueError("Missing/duplicated OpenFace measurement columns")
    selected = [index for index, name in enumerate(names) if name in REQUIRED]
    table = pd.read_csv(io.BytesIO(blob), usecols=selected, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    table.columns = [name.strip() for name in table.columns]
    if table.empty:
        raise ValueError("Empty OpenFace CSV")
    return table.to_dict("records")


def main():
    archive = preparation.DATA / "secondFeature.zip"
    if sha256(archive) != "78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a":
        raise ValueError("Source archive not verified")
    import json
    probe = json.loads((preparation.DATA / "schema-probe.json").read_text())
    verified = []
    with zipfile.ZipFile(archive) as source:
        for example in probe["examples"]:
            blob = source.read(example["file"])
            standard, standard_quality = sequences(read_csv(blob))
            faster, faster_quality = sequences(fast_reader(blob))
            if not np.array_equal(standard, faster) or standard_quality != faster_quality:
                raise ValueError("Optimized source reader changed measurements")
            verified.append({"clip_id": example["clip_id"], "label": example["label"], "byte_identical_features": True})
    print("SOURCE READER verified identical 64-frame features for all four class probes", flush=True)
    preparation.CACHE.mkdir(parents=True, exist_ok=True)
    save_json(preparation.CACHE / "cmose-reader-verification.json", {"reader_source_sha256": sha256(__file__),
        "standard_transform_sha256": sha256(ROOT / "scripts/engagement_facial_features.py"), "probes": verified,
        "method": "C CSV parser selects the same required columns as standard parser; physical transform unchanged"})
    # Only this source-preparation process replaces its CSV reader. Local DAiSEE
    # extraction and the locked scientific transform are untouched.
    preparation.read_csv = fast_reader
    preparation.prepare_source()


if __name__ == "__main__":
    main()
