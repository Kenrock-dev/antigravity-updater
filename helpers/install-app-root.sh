#!/bin/bash
#
# Privileged installer helper for Antigravity Desktop App on Linux.
# Invoked via pkexec by antigravity-updater to atomically replace /opt/antigravity.
#

set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <staged-antigravity-dir>" >&2
    exit 2
fi

STAGED_DIR="$1"
TARGET_DIR="/opt/antigravity"
BACKUP_DIR="/opt/antigravity.backup.$$"
SYMLINK_PATH="/usr/local/bin/antigravity"
DESKTOP_FILE="/usr/share/applications/antigravity.desktop"

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: Must be executed with root privileges (via pkexec or sudo)." >&2
    exit 1
fi

if [ ! -d "$STAGED_DIR" ]; then
    echo "Error: Staged directory does not exist: $STAGED_DIR" >&2
    exit 1
fi

if { [ ! -f "$STAGED_DIR/antigravity" ] && [ ! -f "$STAGED_DIR/antigravity-app" ]; } || [ ! -f "$STAGED_DIR/resources/app.asar" ]; then
    echo "Error: Staged directory does not look like a valid Antigravity app bundle." >&2
    exit 1
fi

# Extract icon.png from app.asar if antigravity.png is missing in the new bundle.
if [ ! -f "$STAGED_DIR/antigravity.png" ] && [ -f "$STAGED_DIR/resources/app.asar" ] && command -v python3 >/dev/null 2>&1; then
    python3 -c '
import json, struct, sys
from pathlib import Path
asar = Path(sys.argv[1])
out = Path(sys.argv[2])
with asar.open("rb") as f:
    prefix = f.read(16)
    header_size = struct.unpack("<I", prefix[4:8])[0]
    string_len = struct.unpack("<I", prefix[12:16])[0]
    header = json.loads(f.read(string_len).decode("utf-8"))
    entry = header.get("files", {}).get("icon.png")
    if entry:
        f.seek(8 + header_size + int(entry["offset"]))
        out.write_bytes(f.read(int(entry["size"])))
' "$STAGED_DIR/resources/app.asar" "$STAGED_DIR/antigravity.png" || true
fi

# Preserve custom icon from existing installation if the new archive still has none.
if [ -f "$TARGET_DIR/antigravity.png" ] && [ ! -f "$STAGED_DIR/antigravity.png" ]; then
    cp -a "$TARGET_DIR/antigravity.png" "$STAGED_DIR/antigravity.png"
fi

# Stage into /opt on the same filesystem so final swap is atomic.
NEW_STAGE="/opt/antigravity.new.$$"
rm -rf "$NEW_STAGE"
cp -a "$STAGED_DIR" "$NEW_STAGE"

chown -R root:root "$NEW_STAGE"
if [ -f "$NEW_STAGE/antigravity-app" ]; then
    chmod 0755 "$NEW_STAGE/antigravity-app"
    if [ ! -e "$NEW_STAGE/antigravity" ]; then
        ln -sfn antigravity-app "$NEW_STAGE/antigravity"
    fi
fi
if [ -f "$NEW_STAGE/antigravity" ]; then
    chmod 0755 "$NEW_STAGE/antigravity"
fi
if [ -f "$NEW_STAGE/chrome-sandbox" ]; then
    chmod 4755 "$NEW_STAGE/chrome-sandbox"
fi

rollback() {
    echo "Error encountered during swap; rolling back..." >&2
    rm -rf "$NEW_STAGE" || true
    if [ -d "$BACKUP_DIR" ] && [ ! -d "$TARGET_DIR" ]; then
        mv "$BACKUP_DIR" "$TARGET_DIR" || true
    fi
}
trap rollback ERR

if [ -d "$TARGET_DIR" ]; then
    mv "$TARGET_DIR" "$BACKUP_DIR"
fi

mv "$NEW_STAGE" "$TARGET_DIR"

# Ensure /usr/local/bin/antigravity points to /opt/antigravity/antigravity
mkdir -p /usr/local/bin
ln -sfn "$TARGET_DIR/antigravity" "$SYMLINK_PATH"

# Ensure desktop entry exists
if [ ! -f "$DESKTOP_FILE" ]; then
    cat > "$DESKTOP_FILE" <<'EOF'
[Desktop Entry]
Name=Antigravity
Comment=Google Antigravity Agentic Desktop Application
Exec=/usr/local/bin/antigravity %U
Icon=/opt/antigravity/antigravity.png
Terminal=false
Type=Application
Categories=Development;IDE;
StartupWMClass=Antigravity
EOF
    chmod 0644 "$DESKTOP_FILE"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi

# Remove old backup only after swap succeeded
rm -rf "$BACKUP_DIR"
trap - ERR

echo "Installed Antigravity Desktop App to $TARGET_DIR successfully."
