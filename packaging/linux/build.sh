#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python -m PyInstaller --noconfirm --clean --onedir --name SvinkaCompanion --paths . --hidden-import keyring.backends.SecretService packaging/desktop_entry.py
./dist/SvinkaCompanion/SvinkaCompanion --self-test
rm -rf dist/linux
mkdir -p dist/linux
cp packaging/linux/{install.sh,uninstall.sh} dist/linux/
cp -r dist/SvinkaCompanion dist/linux/
tar -C dist/linux -czf dist/SvinkaCompanion-linux-x86_64.tar.gz SvinkaCompanion install.sh uninstall.sh
