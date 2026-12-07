#!/bin/bash
#
# Build a Pop!_OS / Debian / Ubuntu .deb installer package for Antigravity Updater.
# Output: dist/antigravity-updater_<version>_all.deb
#

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="$(python3 -c '
import re
from pathlib import Path
text = Path("'"$ROOT_DIR"'/antigravity_updater/__init__.py").read_text()
print(re.search(r"__version__\s*=\s*\"([^\"]+)\"", text).group(1))
')"

PKG_NAME="antigravity-updater"
STAGE_DIR="$ROOT_DIR/build/${PKG_NAME}_${VERSION}_all"
DIST_DIR="$ROOT_DIR/dist"
DEB_PATH="$DIST_DIR/${PKG_NAME}_${VERSION}_all.deb"

rm -rf "$STAGE_DIR"
mkdir -p \
    "$STAGE_DIR/DEBIAN" \
    "$STAGE_DIR/opt/antigravity-updater/antigravity_updater" \
    "$STAGE_DIR/opt/antigravity-updater/helpers" \
    "$STAGE_DIR/opt/antigravity-updater/assets" \
    "$STAGE_DIR/usr/local/bin" \
    "$STAGE_DIR/usr/share/applications" \
    "$STAGE_DIR/usr/share/icons/hicolor/scalable/apps" \
    "$DIST_DIR"

# Application files
cp "$ROOT_DIR/antigravity-updater" "$STAGE_DIR/opt/antigravity-updater/antigravity-updater"
chmod 0755 "$STAGE_DIR/opt/antigravity-updater/antigravity-updater"

cp "$ROOT_DIR/antigravity_updater/"*.py "$STAGE_DIR/opt/antigravity-updater/antigravity_updater/"
chmod 0644 "$STAGE_DIR/opt/antigravity-updater/antigravity_updater/"*.py

cp "$ROOT_DIR/helpers/install-app-root.sh" "$STAGE_DIR/opt/antigravity-updater/helpers/install-app-root.sh"
chmod 0755 "$STAGE_DIR/opt/antigravity-updater/helpers/install-app-root.sh"

cp "$ROOT_DIR/assets/antigravity-updater.svg" "$STAGE_DIR/opt/antigravity-updater/assets/antigravity-updater.svg"
cp "$ROOT_DIR/assets/antigravity-updater.svg" "$STAGE_DIR/usr/share/icons/hicolor/scalable/apps/antigravity-updater.svg"
chmod 0644 "$STAGE_DIR/opt/antigravity-updater/assets/antigravity-updater.svg" \
    "$STAGE_DIR/usr/share/icons/hicolor/scalable/apps/antigravity-updater.svg"

# Command symlink
ln -s "/opt/antigravity-updater/antigravity-updater" "$STAGE_DIR/usr/local/bin/antigravity-updater"

# System-wide desktop entry
cat > "$STAGE_DIR/usr/share/applications/antigravity-updater.desktop" <<'EOF'
[Desktop Entry]
Name=Antigravity Updater
GenericName=Software Updater
Comment=Check for and install Google Antigravity updates on Pop!_OS
Exec=/usr/local/bin/antigravity-updater
Icon=antigravity-updater
Terminal=false
Type=Application
Categories=System;Utility;Development;
Keywords=antigravity;update;upgrade;google;agy;
StartupNotify=true
EOF
chmod 0644 "$STAGE_DIR/usr/share/applications/antigravity-updater.desktop"

# Debian control metadata
INSTALLED_SIZE_KB="$(du -sk "$STAGE_DIR" | awk '{print $1}')"
cat > "$STAGE_DIR/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $INSTALLED_SIZE_KB
Maintainer: Kenrock-dev <https://github.com/Kenrock-dev>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, policykit-1 | pkexec, curl, tar
Description: Native Pop!_OS / Debian software updater for Google Antigravity
 Checks for official Google Antigravity Desktop App and CLI (agy) updates,
 displays release notes, atomically installs updates with pkexec, extracts the
 desktop icon, and optionally relaunches Antigravity.
EOF

cat > "$STAGE_DIR/DEBIAN/postinst" <<'EOF'
#!/bin/bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
chmod 0755 "$STAGE_DIR/DEBIAN/postinst"

cat > "$STAGE_DIR/DEBIAN/postrm" <<'EOF'
#!/bin/bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
chmod 0755 "$STAGE_DIR/DEBIAN/postrm"

chmod -R go-w "$STAGE_DIR"
chmod 0755 "$STAGE_DIR/DEBIAN"
dpkg-deb --build --root-owner-group "$STAGE_DIR" "$DEB_PATH"
echo "Built Debian package: $DEB_PATH"
