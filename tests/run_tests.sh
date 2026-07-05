#!/usr/bin/env bash
# Offline unit tests for material3-components. No network required.
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"
python3 -m unittest discover -s tests -v
