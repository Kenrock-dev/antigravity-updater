# Antigravity Updater for Linux

A native GTK3 desktop application (with CLI support) that checks for official Google Antigravity updates on Linux (Debian, Ubuntu, Linux Mint, Pop!_OS, and more), displays release notes, installs updates safely, fixes the missing Antigravity launcher icon, and relaunches Antigravity.

## Installation

### Option 1: Install via `.deb` Package (Debian / Ubuntu / Linux Mint / Pop!_OS)

Download `antigravity-updater_1.1.0_all.deb` from [Releases](https://github.com/Kenrock-dev/antigravity-updater/releases) (or build it locally with `./build-deb.sh`) and install:

```bash
sudo apt install ./antigravity-updater_1.1.0_all.deb
```

### Option 2: One-Line User Install

```bash
curl -fsSL https://raw.githubusercontent.com/Kenrock-dev/antigravity-updater/main/install.sh | bash
```

### Option 3: Run from Source

```bash
git clone https://github.com/Kenrock-dev/antigravity-updater.git
cd antigravity-updater
./install-launcher.sh
```

## What It Checks & Updates

| Component | Local Detection | Official Source | Install Method |
|---|---|---|---|
| **Antigravity Desktop App** | Reads `package.json` from `/opt/antigravity/resources/app.asar` | `https://antigravity.google/download/` (`Antigravity.tar.gz`) & `changelog.md` | Downloads, extracts, verifies bundle, atomically swaps `/opt/antigravity` via `pkexec`, extracts `icon.png` |
| **Antigravity CLI (`agy`)** | Runs `~/.local/bin/agy --version` | Official CLI JSON manifest (`linux_amd64.json` / `linux_arm64.json`) | Downloads, verifies **SHA-512**, atomically replaces `~/.local/bin/agy` (no root required) |

## CLI Flags

```bash
antigravity-updater --check             # Exit 10 if update available, 0 if up to date
antigravity-updater --json              # Machine-readable JSON output
antigravity-updater --update-all --launch
antigravity-updater --update-app --launch
```

## Build the `.deb` Installer Locally

```bash
./build-deb.sh
# Outputs: dist/antigravity-updater_1.1.0_all.deb
```
