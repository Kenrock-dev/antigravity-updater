#!/bin/bash
#
# Install Antigravity Updater into the Pop!_OS Application Launcher & ~/.local/bin.
#

set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

chmod +x "$APP_DIR/antigravity-updater"
chmod +x "$APP_DIR/helpers/install-app-root.sh"

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"

ln -sfn "$APP_DIR/antigravity-updater" "$BIN_DIR/antigravity-updater"
cp "$APP_DIR/assets/antigravity-updater.svg" "$ICON_DIR/antigravity-updater.svg"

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

echo "Installed Antigravity Updater!"
echo "  - App Launcher: $APPS_DIR/antigravity-updater.desktop"
echo "  - Command:      $BIN_DIR/antigravity-updater"
echo ""
echo "You can now open 'Antigravity Updater' from your Pop!_OS launcher or run 'antigravity-updater'."
