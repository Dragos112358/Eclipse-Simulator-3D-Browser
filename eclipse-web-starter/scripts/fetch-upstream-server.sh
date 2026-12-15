#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ORIGINAL_DIR="$ROOT/backend/original"
SERVER_DEST="$ORIGINAL_DIR/Server.py"
LICENSE_DEST="$ORIGINAL_DIR/LICENSE"
BASE_URL="https://raw.githubusercontent.com/Dragos112358/Eclipse-Simulator-3D/ac1f038b2a91e40f60824c37e2bbdb77f0c949f6"
EXPECTED_SERVER="e8f7cbfc3af7f10dfc4f57bba3780ea606ffc4d4"
EXPECTED_LICENSE="de0586d6530c49bb2ef2bb95811450b2a2479851"

mkdir -p "$ORIGINAL_DIR"
curl --fail --location --retry 3 "$BASE_URL/Server/Server.py" --output "$SERVER_DEST"
curl --fail --location --retry 3 "$BASE_URL/LICENSE" --output "$LICENSE_DEST"

if command -v git >/dev/null 2>&1; then
  ACTUAL_SERVER="$(git hash-object "$SERVER_DEST")"
  ACTUAL_LICENSE="$(git hash-object "$LICENSE_DEST")"
else
  ACTUAL_SERVER="$(python3 -c 'import hashlib, pathlib, sys; b=pathlib.Path(sys.argv[1]).read_bytes(); print(hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest())' "$SERVER_DEST")"
  ACTUAL_LICENSE="$(python3 -c 'import hashlib, pathlib, sys; b=pathlib.Path(sys.argv[1]).read_bytes(); print(hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest())' "$LICENSE_DEST")"
fi
if [[ "$ACTUAL_SERVER" != "$EXPECTED_SERVER" || "$ACTUAL_LICENSE" != "$EXPECTED_LICENSE" ]]; then
    echo "Upstream source hash mismatch; refusing to use an unexpected revision." >&2
    echo "Server.py: $ACTUAL_SERVER (expected $EXPECTED_SERVER)" >&2
    echo "LICENSE:   $ACTUAL_LICENSE (expected $EXPECTED_LICENSE)" >&2
  rm -f "$SERVER_DEST" "$LICENSE_DEST"
  exit 1
fi

echo "Fetched pinned upstream source and license into: $ORIGINAL_DIR"
echo "Commit: ac1f038b2a91e40f60824c37e2bbdb77f0c949f6"
