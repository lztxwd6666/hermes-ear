#!/usr/bin/env sh
# The QR code grants control of your instance. Do not share it.
set -eu
cd "$(dirname "$0")/.."
umask 077
test -s runtime/pair.json || { echo 'Run deploy/setup.py first.' >&2; exit 1; }
temp="$(mktemp runtime/.pair-XXXXXX)"
trap 'rm -f "$temp"' EXIT
docker compose run --no-deps --rm -T voice python -c '
import qrcode,sys
from qrcode.image.svg import SvgPathFillImage
qr = qrcode.make(sys.stdin.read().strip(),image_factory=SvgPathFillImage)
qr.save(sys.stdout.buffer)
' < runtime/pair.json > "$temp"
test -s "$temp"
mv "$temp" runtime/pair.svg
echo "Open runtime/pair.svg privately and scan with Hermes Ear."
