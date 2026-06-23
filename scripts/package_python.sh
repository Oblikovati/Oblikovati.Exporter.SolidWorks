#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
#
# Assembles the release zip for the SolidWorks Python exporter: the deploy/ layout
# (README) plus the export script and the exporter package, side by side so the script
# can import the package. Nothing is compiled or registered.
#
# Usage: scripts/package_python.sh <version> <out-zip>
set -euo pipefail

VERSION="${1:?usage: package_python.sh <version> <out-zip>}"
OUTZIP="${2:?missing output zip path}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

case "$OUTZIP" in
    /*) ;;
    *) OUTZIP="$PWD/$OUTZIP" ;;
esac

STAGE="$(mktemp -d)"
cp -r "$ROOT/deploy/." "$STAGE/"
cp "$ROOT/python/script/oblikovati_export.py" "$STAGE/"
cp -r "$ROOT/python/oblikovati_exporter_sw" "$STAGE/"
find "$STAGE/oblikovati_exporter_sw" -name '__pycache__' -type d -prune -exec rm -rf {} +

echo "$VERSION" > "$STAGE/VERSION"
rm -f "$OUTZIP"
( cd "$STAGE" && zip -r -q "$OUTZIP" . )
echo "packaged $OUTZIP:"
( cd "$STAGE" && find . -type f | sort | sed 's/^/  /' )
