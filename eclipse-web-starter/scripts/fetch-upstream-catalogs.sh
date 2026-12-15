#!/usr/bin/env bash
set -euo pipefail

# Pinned to the same upstream revision used for the browser-port source review.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${REPO_ROOT}/backend/original/Content/Encoder"
BASE_URL="https://raw.githubusercontent.com/Dragos112358/Eclipse-Simulator-3D/ac1f038b2a91e40f60824c37e2bbdb77f0c949f6/Content/Encoder"

mkdir -p "${DEST}"

fetch_and_verify() {
  local filename="$1"
  local expected_blob_sha="$2"
  local target="${DEST}/${filename}"

  echo "Fetching ${filename}..."
  curl --fail --location --retry 3 --retry-delay 2 --connect-timeout 20 \
    "${BASE_URL}/${filename}" -o "${target}.download"
  mv "${target}.download" "${target}"

  local actual_blob_sha
  actual_blob_sha="$(python3 - "${target}" <<'PY'
import hashlib
import pathlib
import sys
path = pathlib.Path(sys.argv[1])
data = path.read_bytes()
header = f"blob {len(data)}\0".encode("ascii")
print(hashlib.sha1(header + data).hexdigest())
PY
)"

  if [[ "${actual_blob_sha}" != "${expected_blob_sha}" ]]; then
    echo "ERROR: SHA mismatch for ${filename}" >&2
    echo "Expected: ${expected_blob_sha}" >&2
    echo "Actual:   ${actual_blob_sha}" >&2
    rm -f "${target}"
    exit 1
  fi
  echo "Verified ${filename} (${actual_blob_sha})"
}

fetch_and_verify "Eclipse_de_soare.txt" "ca59c57a744bd008944b1849996ae8d3075481e1"
fetch_and_verify "Eclipse_de_luna.txt" "d37e711739e0b3d09b3eaddc49c0c06d0635ffef"
fetch_and_verify "CountryPoints.csv" "2ad8fa276b3c6243bc8c08e4afee435f4a393528"

echo "Original eclipse catalogues installed in: ${DEST}"
