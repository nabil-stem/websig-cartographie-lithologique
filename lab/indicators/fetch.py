"""Download the NASA EMIT L2B mineral maps (EMITL2BMIN v002) matching our two real EMIT scenes.

The bearer token is read from the project .env (WEBSIG_EARTHDATA_TOKEN), exactly as the
application does, and sent only to Earthdata hosts (geocore.acquisition.download_file).
Every file is checked against the size and SHA-512 published in NASA's public catalogue (CMR):
a first download, cut by an interrupted session, had the right size but the wrong content.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from geocore.acquisition import download_file

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "lab" / "data" / "emit_l2b"
BASE = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL2BMIN.002"
CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
GRANULES = {
    "khouribga": "EMIT_L2B_MIN_002_20220819T140214",
    "youssoufia": "EMIT_L2B_MIN_002_20230816T145151",
}


def token() -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "WEBSIG_EARTHDATA_TOKEN":
            return value.strip().strip('"')
    sys.exit("WEBSIG_EARTHDATA_TOKEN absent de .env")


def catalogue_entry(granule: str) -> dict:
    """Size and checksum of ``<granule>.nc`` from the public CMR record."""
    url = f"{CMR}?short_name=EMITL2BMIN&version=002&granule_ur={granule}"
    with urllib.request.urlopen(url, timeout=60) as response:   # noqa: S310 (fixed NASA host)
        items = json.load(response)["items"]
    if len(items) != 1:
        sys.exit(f"{granule} : {len(items)} enregistrement(s) CMR")
    files = items[0]["umm"]["DataGranule"]["ArchiveAndDistributionInformation"]
    entry = next(f for f in files if f["Name"] == f"{granule}.nc")
    return {"size": int(entry["SizeInBytes"]), "sha512": entry["Checksum"]["Value"].lower()}


def sha512(path: Path) -> str:
    digest = hashlib.sha512()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    bearer = token()
    for site, granule in GRANULES.items():
        dest = OUT / f"{granule}.nc"
        expected = catalogue_entry(granule)
        if dest.exists() and sha512(dest) == expected["sha512"]:
            print(site, "déjà présent et vérifié", dest.stat().st_size // 2**20, "Mio")
            continue
        if dest.exists():
            print(site, "fichier corrompu (SHA-512 différent) : nouveau téléchargement")
            dest.unlink()
        info = download_file(f"{BASE}/{granule}/{granule}.nc", dest, bearer_token=bearer,
                             expected_size=expected["size"], checksum=expected["sha512"],
                             checksum_algorithm="sha512")
        print(site, info["bytes"] // 2**20, "Mio, SHA-512 vérifié :", info["checksum_verified"])


if __name__ == "__main__":
    main()
