#!/bin/bash
#
# One-line remote/local installer for Antigravity Updater (Kenrock-dev/antigravity-updater).
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/Kenrock-dev/antigravity-updater/main/install.sh | bash
#

set -euo pipefail

REPO="Kenrock-dev/antigravity-updater"
INSTALL_DIR="$HOME/.local/share/antigravity-updater"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "Installing Antigravity Updater..."

if [ -f "$(dirname "${BASH_SOURCE[0]:-}")/antigravity-updater" ] 2>/dev/null; then
    SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    mkdir -p "$INSTALL_DIR"
    cp -a "$SRC_DIR/antigravity-updater" "$SRC_DIR/antigravity_updater" "$SRC_DIR/helpers" "$SRC_DIR/assets" "$INSTALL_DIR/"
else
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_DIR"' EXIT
    ARCHIVE_URL="https://github.com/$REPO/archive/refs/heads/main.tar.gz"
    echo "Downloading from $ARCHIVE_URL..."
    curl -fsSL "$ARCHIVE_URL" -o "$TMP_DIR/repo.tar.gz"
    tar -xzf "$TMP_DIR/repo.tar.gz" -C "$TMP_DIR"
    EXTRACTED_DIR="$(find "$TMP_DIR" -maxdepth 1 -type d -name 'antigravity-updater*' | head -n 1)"
    if [ -z "$EXTRACTED_DIR" ]; then
        echo "Error: Failed to extract repository archive." >&2
        exit 1
    fi
    rm -rf "$INSTALL_DIR"
    mkdir -p "$INSTALL_DIR"
    cp -a "$EXTRACTED_DIR/antigravity-updater" "$EXTRACTED_DIR/antigravity_updater" "$EXTRACTED_DIR/helpers" "$EXTRACTED_DIR/assets" "$INSTALL_DIR/"
fi

chmod +x "$INSTALL_DIR/antigravity-updater" "$INSTALL_DIR/helpers/install-app-root.sh"

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"
ln -sfn "$INSTALL_DIR/antigravity-updater" "$BIN_DIR/antigravity-updater"
cp "$INSTALL_DIR/assets/antigravity-updater.svg" "$ICON_DIR/antigravity-updater.svg"

cat > "$APPS_DIR/antigravity-updater.desktop" <<EOF
[Desktop Entry]
Name=Antigravity Updater
GenericName=Software Updater
Comment=Check for and install Google Antigravity updates on Pop!_OS
Exec=$BIN_DIR/antigravity-updater
Icon=$ICON_DIR/antigravity-updater.svg
Terminal=false
Type=Application
Categories=System;Utility;Development;
Keywords=antigravity;update;upgrade;google;agy;
StartupNotify=true
EOF

chmod 0644 "$APPS_DIR/antigravity-updater.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

echo "Antigravity Updater installed successfully!"
echo "Launch 'Antigravity Updater' from your application menu or run: antigravity-updater"
