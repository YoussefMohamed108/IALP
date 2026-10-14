"""Small unauthenticated HTTP-range schema probe of the official CMOSE ZIP."""
import csv
import io
import json
import urllib.request
import zipfile

from scripts.engagement_backbone_data import ROOT, save_json
from scripts.prepare_openface_research_assets import DATA, REVISION


class RangeFile(io.RawIOBase):
    def __init__(self):
        self.position = 0
        self.size = 3947566077
        self.requests = 0
        self.bytes_read = 0

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        self.position = offset if whence == 0 else self.position + offset if whence == 1 else self.size + offset
        if self.position < 0:
            raise ValueError("Negative archive position")
        return self.position

    def tell(self):
        return self.position

    def read(self, size=-1):
        size = min(size if size >= 0 else self.size - self.position, self.size - self.position)
        if size <= 0:
            return b""
        if size > 16 * 1024 * 1024:
            raise ValueError("Probe range too large")
        start, end = self.position, self.position + size - 1
        url = f"https://huggingface.co/datasets/cwuau/CMOSE/resolve/{REVISION}/secondFeature.zip?download=true&schema_probe={start}"
        request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
        with urllib.request.urlopen(request, timeout=60) as response:
            if response.status != 206 or not response.headers.get("Content-Range", "").startswith(f"bytes {start}-"):
                raise ValueError("Source did not honor bounded range probe")
            blob = response.read(size + 1)
        if len(blob) != size:
            raise ValueError("Unexpected probe length")
        self.position += size
        self.requests += 1
        self.bytes_read += size
        return blob


def main():
    source = RangeFile()
    labels = json.loads((ROOT / "data/datasets/raw/engagement/cmose-visual-20261014/final_data_1.json").read_text())
    with zipfile.ZipFile(source) as archive:
        files = [info for info in archive.infolist() if info.filename.lower().endswith(".csv")]
        by_id = {info.filename.rsplit("/", 1)[-1][:-4]: info for info in files}
        examples = []
        for label in ("Highly Disengage", "Disengage", "Engage", "Highly Engage"):
            key = next(key for key, value in sorted(labels.items()) if value["split"] == "train" and value["label"] == label and key in by_id)
            info = by_id[key]
            blob = archive.read(info)  # ZIP CRC checked for each probed member.
            reader = csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))
            rows = list(reader)
            examples.append({"clip_id": key, "label": label, "file": info.filename, "bytes": len(blob), "rows": len(rows),
                "columns": reader.fieldnames, "first_row": rows[0] if rows else None})
        result = {"revision": REVISION, "csv_files": len(files), "uncompressed_csv_bytes": sum(info.file_size for info in files),
            "inventory_labeled_ids_missing_csv": len(set(labels) - set(by_id)), "range_requests": source.requests,
            "bytes_fetched": source.bytes_read, "examples": examples}
    DATA.mkdir(parents=True, exist_ok=True)
    save_json(DATA / "schema-probe.json", result)
    print(json.dumps({**{key: value for key, value in result.items() if key != "examples"},
        "examples": [{key: value for key, value in example.items() if key not in ("columns", "first_row")}
                     for example in examples]}, indent=2))


if __name__ == "__main__":
    main()
