"""Official public research dependencies for the facial-sequence study.

Preserves partial downloads, source licenses, checksums and original archives.
Never installs globally or publishes a binary. CMOSE CSVs are read in the ZIP.
"""
import hashlib
import json
import time
import urllib.request
import urllib.error
import zipfile

from scripts.engagement_backbone_data import ROOT, save_json, sha256

REVISION = "5e951240767f68fd454673b4f7606354fb28f63f"
DATA = ROOT / "data/datasets/raw/engagement/cmose-openface-20261014"
TOOL = ROOT / "data/tools/openface-2.2.0-research"
ASSETS = (
    (TOOL / "OpenFace_2.2.0_win_x64.zip",
     "https://github.com/TadasBaltrusaitis/OpenFace/releases/download/OpenFace_2.2.0/OpenFace_2.2.0_win_x64.zip",
     129761013, None),
    (DATA / "secondFeature.zip",
     f"https://huggingface.co/datasets/cwuau/CMOSE/resolve/{REVISION}/secondFeature.zip?download=true",
     3947566077, "78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a"),
)


def download_once(path, url, size, expected):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        digest = sha256(path)
        if path.stat().st_size != size or (expected and digest != expected):
            raise ValueError(f"Existing asset differs; preserved: {path}")
        return digest
    partial = path.with_suffix(path.suffix + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > size:
        raise ValueError("Partial exceeds declared size")
    if offset < size:
        # Distinct resume URL avoids a cached response for a previous range.
        request = urllib.request.Request(url + ("&" if "?" in url else "?") + f"resume_offset={offset}",
            headers={"User-Agent": "IALP-academic-research", "Range": f"bytes={offset}-{size-1}"})
        with urllib.request.urlopen(request, timeout=60) as response:
            if response.status == 206 and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                raise ValueError("Unexpected HTTP resume range")
            if offset and response.status != 206:
                raise ValueError("Resume not honored; partial retained")
            with partial.open("ab" if offset else "wb") as stream:
                last = time.monotonic()
                while block := response.read(4 * 1024 * 1024):
                    stream.write(block)
                    offset += len(block)
                    if offset > size:
                        raise ValueError("Unexpected asset size")
                    if time.monotonic() - last > 10:
                        print(f"DOWNLOAD {path.name}: {offset/1e6:.1f}/{size/1e6:.1f} MB", flush=True)
                        last = time.monotonic()
    digest = sha256(partial)
    if partial.stat().st_size != size or (expected and digest != expected):
        raise ValueError("Checksum/size mismatch; partial retained")
    partial.replace(path)
    print(f"VERIFIED {path.name} sha256={digest}", flush=True)
    return digest


def download(path, url, size, expected):
    for attempt in range(6):
        try:
            return download_once(path, url, size, expected)
        except (OSError, urllib.error.URLError) as error:
            if attempt == 5:
                raise
            print(f"DOWNLOAD interrupted ({type(error).__name__}); preserving bytes and resuming attempt {attempt + 2}/6", flush=True)
            time.sleep(3)


def main():
    receipts = []
    for path, url, size, expected in ASSETS:
        digest = download(path, url, size, expected)
        receipts.append({"file": str(path.relative_to(ROOT)), "url": url, "size": size,
                         "sha256": digest, "publisher_sha256_available": expected is not None})
        if path.parent == TOOL:
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    destination = (TOOL / info.filename).resolve()
                    if not destination.is_relative_to(TOOL.resolve()):
                        raise ValueError("Unsafe dependency archive path")
                    if info.is_dir():
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    blob = archive.read(info)  # ZIP CRC checked by Python.
                    if destination.exists():
                        if hashlib.sha256(destination.read_bytes()).digest() != hashlib.sha256(blob).digest():
                            raise ValueError(f"Existing dependency differs: {destination}")
                    else:
                        destination.write_bytes(blob)
            binaries = list(TOOL.rglob("FeatureExtraction.exe"))
            if len(binaries) != 1:
                raise ValueError("Expected one official feature extractor")
            save_json(TOOL / "source.json", {"release": "OpenFace_2.2.0", "release_commit": "658a6a1",
                "download": receipts[-1], "binary": str(binaries[0].relative_to(ROOT)),
                "binary_sha256": sha256(binaries[0]), "usage": "Local academic/noncommercial research only; see bundled license"})
            print("EXTRACTOR " + str(binaries[0]), flush=True)
    save_json(DATA / "downloads.json", {"revision": REVISION, "gated": False, "credentials_used": False,
        "license": "CC BY-SA 4.0, CMOSE dataset", "assets": receipts,
        "csvs_extracted_to_disk": False, "audio_downloaded": False})
    with zipfile.ZipFile(DATA / "secondFeature.zip") as archive:
        files = [info for info in archive.infolist() if info.filename.lower().endswith(".csv")]
        print(json.dumps({"csv_files": len(files), "uncompressed_csv_bytes": sum(info.file_size for info in files),
            "first_files": [info.filename for info in files[:4]]}), flush=True)


if __name__ == "__main__":
    main()
