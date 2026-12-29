#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="/mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/Photos"
DEST_DIR="docs/images/art-gallery"

if [[ ! -d "$SOURCE_DIR" ]]; then
  echo "ERROR: Photos directory not found: $SOURCE_DIR" >&2
  exit 1
fi

mkdir -p "$DEST_DIR"

# Validate all 12 inputs before copying anything.
for n in {407..418}; do
  file="$SOURCE_DIR/Captură ecran ($n).png"
  if [[ ! -f "$file" ]]; then
    echo "ERROR: Missing screenshot: $file" >&2
    exit 1
  fi
done

index=1
for n in {407..418}; do
  source_file="$SOURCE_DIR/Captură ecran ($n).png"
  target_file="$DEST_DIR/$(printf '%02d' "$index").png"
  cp "$source_file" "$target_file"
  echo "Copied: $source_file -> $target_file"
  ((index += 1))
done

echo
echo "Done. 12 gallery images are now in $DEST_DIR"
