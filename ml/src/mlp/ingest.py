"""Stage `ingest`: download the raw dataset and refuse it if the MD5 doesn't match."""

import hashlib
import sys
import urllib.request

from mlp.io import ROOT, load_params

OUT = ROOT / "data" / "raw" / "electricity.arff"


def main() -> int:
    p = load_params()["ingest"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".part")
    urllib.request.urlretrieve(p["url"], tmp)
    md5 = hashlib.md5(tmp.read_bytes()).hexdigest()
    if md5 != p["md5"]:
        tmp.unlink()
        print(f"ingest: MD5 mismatch: expected {p['md5']}, got {md5}", file=sys.stderr)
        return 1
    tmp.replace(OUT)
    print(f"ingest: wrote {OUT.relative_to(ROOT)} (md5 {md5})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
