"""Version discovery and release checking for Google Antigravity on Linux."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import struct
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DOWNLOAD_PAGE_URL = "https://antigravity.google/download/"
CHANGELOG_URL = "https://antigravity.google/docs/changelog.md"
CLI_MANIFEST_BASE_URL = (
    "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests"
)

DEFAULT_APP_DIR = Path("/opt/antigravity")
DEFAULT_APP_BIN = Path("/usr/local/bin/antigravity")
DEFAULT_CLI_BIN = Path.home() / ".local" / "bin" / "agy"

USER_AGENT = "AntigravityUpdater/1.0 (Linux; Pop!_OS)"
HTTP_TIMEOUT = 20


@dataclass
class ComponentStatus:
    """Update status for an Antigravity component."""

    key: str  # "app" or "cli"
    name: str
    install_path: str
    installed_version: Optional[str] = None
    latest_version: Optional[str] = None
    build_id: Optional[str] = None
    download_url: Optional[str] = None
    sha512: Optional[str] = None
    release_date: Optional[str] = None
    release_notes: str = ""
    error: Optional[str] = None

    @property
    def is_installed(self) -> bool:
        return self.installed_version is not None

    @property
    def update_available(self) -> bool:
        if not self.latest_version:
            return False
        if not self.installed_version:
            return True
        return compare_versions(self.latest_version, self.installed_version) > 0


def parse_version(version_str: str) -> tuple[int, ...]:
    """Convert a version string like 'v2.38.0-123' into a comparable int tuple."""
    cleaned = version_str.strip().lstrip("vV")
    core = cleaned.split("-", 1)[0]
    parts: list[int] = []
    for token in core.split("."):
        match = re.match(r"(\d+)", token)
        parts.append(int(match.group(1)) if match else 0)
    return tuple(parts)


def compare_versions(v1: str, v2: str) -> int:
    """Return 1 if v1 > v2, -1 if v1 < v2, 0 if equal."""
    t1 = parse_version(v1)
    t2 = parse_version(v2)
    max_len = max(len(t1), len(t2))
    p1 = t1 + (0,) * (max_len - len(t1))
    p2 = t2 + (0,) * (max_len - len(t2))
    if p1 > p2:
        return 1
    if p1 < p2:
        return -1
    return 0


def detect_arch() -> tuple[str, str]:
    """Return (app_arch, cli_platform) for this Linux machine."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        app_arch = "linux-x64"
        cli_arch = "amd64"
    elif machine in ("aarch64", "arm64"):
        app_arch = "linux-arm"
        cli_arch = "arm64"
    else:
        raise RuntimeError(f"Unsupported CPU architecture: {machine}")

    is_musl = (
        Path("/lib/libc.musl-x86_64.so.1").exists()
        or Path("/lib/libc.musl-aarch64.so.1").exists()
    )
    cli_platform = f"linux_{cli_arch}_musl" if is_musl else f"linux_{cli_arch}"
    return app_arch, cli_platform


def http_get_text(url: str, timeout: int = HTTP_TIMEOUT) -> str:
    """Perform an HTTP GET request and decode the response as UTF-8."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def read_installed_app_version(app_dir: Path = DEFAULT_APP_DIR) -> Optional[str]:
    """Read the installed Antigravity Desktop App version from resources/app.asar."""
    asar_path = app_dir / "resources" / "app.asar"
    if not asar_path.is_file():
        return None

    try:
        with asar_path.open("rb") as fh:
            prefix = fh.read(16)
            if len(prefix) < 16:
                return None
            # Chromium Pickle header:
            # 0..4: size_pickle_payload_size (4)
            # 4..8: header_size (total size of the header pickle)
            # 8..12: header_string_pickle_payload_size
            # 12..16: header_string_length
            header_size = struct.unpack("<I", prefix[4:8])[0]
            string_len = struct.unpack("<I", prefix[12:16])[0]
            header_json_bytes = fh.read(string_len)
            header = json.loads(header_json_bytes.decode("utf-8"))
            pkg_entry = header.get("files", {}).get("package.json")
            if not pkg_entry:
                return None
            offset = int(pkg_entry["offset"])
            size = int(pkg_entry["size"])
            data_start = 8 + header_size
            fh.seek(data_start + offset)
            pkg = json.loads(fh.read(size).decode("utf-8"))
            version = pkg.get("version")
            return str(version).strip() if version else None
    except (OSError, ValueError, KeyError, json.JSONDecodeError, struct.error):
        return None


def find_cli_binary() -> Optional[Path]:
    """Locate the installed agy CLI binary."""
    if DEFAULT_CLI_BIN.is_file() and os.access(DEFAULT_CLI_BIN, os.X_OK):
        return DEFAULT_CLI_BIN
    found = shutil.which("agy")
    return Path(found) if found else None


def read_installed_cli_version() -> tuple[Optional[str], str]:
    """Return (installed_version, binary_path) for the agy CLI."""
    binary = find_cli_binary()
    if not binary:
        return None, str(DEFAULT_CLI_BIN)

    try:
        proc = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        match = re.search(r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z._-]+)?)", output)
        return (match.group(1) if match else None), str(binary)
    except (OSError, subprocess.SubprocessError):
        return None, str(binary)


def extract_release_notes(changelog_md: str, section_heading: str) -> tuple[Optional[str], str]:
    """Extract the latest release date and notes under a changelog section heading."""
    section_pattern = re.compile(
        rf"^##\s+{re.escape(section_heading)}\s*$", re.MULTILINE
    )
    sec_match = section_pattern.search(changelog_md)
    if not sec_match:
        return None, ""

    remainder = changelog_md[sec_match.end() :]
    next_section = re.search(r"^##\s+", remainder, re.MULTILINE)
    section_body = remainder[: next_section.start()] if next_section else remainder

    # Match the first release heading: ### [v2.38.0](...) or ### v2.38.0
    release_matches = list(
        re.finditer(r"^###\s+(?:\[)?v?(\d+\.\d+\.\d+).*$", section_body, re.MULTILINE)
    )
    if not release_matches:
        return None, ""

    start = release_matches[0].end()
    end = release_matches[1].start() if len(release_matches) > 1 else len(section_body)
    latest_block = section_body[start:end].strip()

    date_match = re.search(
        r"^(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}$",
        latest_block,
        re.MULTILINE,
    )
    release_date = date_match.group(0) if date_match else None

    # Clean up markdown noise for readable display
    lines: list[str] = []
    for raw_line in latest_block.splitlines():
        line = raw_line.strip()
        if line in ("Latest", release_date or ""):
            continue
        if line.startswith("### "):
            lines.append(line[4:].strip())
            lines.append("")
        elif line.startswith("**") and line.endswith("**"):
            lines.append("")
            lines.append(line.strip("*"))
        elif line.startswith("*"):
            cleaned = re.sub(r"^\*\s+", "• ", line)
            lines.append(cleaned)
        elif line:
            lines.append(line)

    return release_date, "\n".join(lines).strip()


def fetch_latest_app_release(app_arch: str) -> tuple[str, Optional[str], str]:
    """Scrape the official Antigravity download page for the Linux Desktop App URL.

    Returns (version, build_id, download_url).
    """
    html = http_get_text(DOWNLOAD_PAGE_URL)
    pattern = re.compile(
        rf"https://storage\.googleapis\.com/antigravity-public/antigravity-hub/"
        rf"(\d+\.\d+\.\d+)(?:-([0-9A-Za-z._-]+))?/{re.escape(app_arch)}/Antigravity\.tar\.gz"
    )
    match = pattern.search(html)
    if not match:
        raise RuntimeError(
            f"Could not find a {app_arch} Antigravity.tar.gz download link on {DOWNLOAD_PAGE_URL}"
        )
    version = match.group(1)
    build_id = match.group(2)
    return version, build_id, match.group(0)


def fetch_latest_cli_release(cli_platform: str) -> tuple[str, str, str]:
    """Fetch the official Antigravity CLI JSON manifest.

    Returns (version, download_url, sha512).
    """
    manifest_url = f"{CLI_MANIFEST_BASE_URL}/{cli_platform}.json"
    payload = json.loads(http_get_text(manifest_url))
    version = str(payload.get("version", "")).strip()
    url = str(payload.get("url", "")).strip()
    sha512 = str(payload.get("sha512", "")).strip()
    if not version or not url:
        raise RuntimeError(f"Malformed CLI manifest from {manifest_url}")
    return version, url, sha512


def check_all_updates(
    app_dir: Path = DEFAULT_APP_DIR,
) -> tuple[ComponentStatus, ComponentStatus]:
    """Check both Antigravity Desktop App and Antigravity CLI for updates."""
    app_arch, cli_platform = detect_arch()

    changelog_md = ""
    try:
        changelog_md = http_get_text(CHANGELOG_URL, timeout=15)
    except (urllib.error.URLError, TimeoutError, OSError):
        changelog_md = ""

    # 1. Antigravity Desktop App
    app_status = ComponentStatus(
        key="app",
        name="Antigravity Desktop App",
        install_path=str(app_dir),
        installed_version=read_installed_app_version(app_dir),
    )
    try:
        version, build_id, url = fetch_latest_app_release(app_arch)
        app_status.latest_version = version
        app_status.build_id = build_id
        app_status.download_url = url
        if changelog_md:
            app_status.release_date, app_status.release_notes = extract_release_notes(
                changelog_md, "Antigravity App"
            )
    except Exception as exc:  # noqa: BLE001
        app_status.error = str(exc)

    # 2. Antigravity CLI (agy)
    cli_ver, cli_path = read_installed_cli_version()
    cli_status = ComponentStatus(
        key="cli",
        name="Antigravity CLI (agy)",
        install_path=cli_path,
        installed_version=cli_ver,
    )
    try:
        version, url, sha512 = fetch_latest_cli_release(cli_platform)
        cli_status.latest_version = version
        cli_status.download_url = url
        cli_status.sha512 = sha512
        if changelog_md:
            cli_status.release_date, cli_status.release_notes = extract_release_notes(
                changelog_md, "Antigravity CLI"
            )
    except Exception as exc:  # noqa: BLE001
        cli_status.error = str(exc)

    return app_status, cli_status
