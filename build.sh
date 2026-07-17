#!/bin/bash
set -e

pip install -r requirements.txt pyinstaller

pyinstaller --noconfirm bit-viewer.spec

echo "Built: dist/bit-viewer.app"
