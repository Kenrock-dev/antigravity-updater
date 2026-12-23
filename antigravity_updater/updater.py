"""Download, verify, install, and launch Antigravity updates on Linux."""

from __future__ import annotations

import hashlib
import os
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .checker import ComponentStatus, DEFAULT_APP_BIN, DEFAULT_APP_DIR, USER_AGENT

STAGING_ROOT = Path.home() / ".cache" / "antigravity-updater"
HELPER_SCRIPT = Path(__file__).resolve().parent.parent / "helpers" / "install-app-root.sh"

ProgressCallback = Callable[[float, str], None]
LogCallback = Callable[[str], None]


class UpdateCancelledError(Exception):
    """Raised when the user cancels an in-progress update."""


def is_app_running() -> list[int]:
    """Return PIDs of running Antigravity desktop app processes (excluding this updater)."""
    try:
        proc = subprocess.run(
            ["pgrep", "-f", "/opt/antigravity/antigravity"],
            capture_output=True,
            text=True,
            check=False,
        )
        pids: list[int] = []
        my_pid = os.getpid()
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.isdigit():
                pid = int(line)
                if pid != my_pid:
                    pids.append(pid)
        return pids
    except OSError:
        return []


def close_running_app(log: Optional[LogCallback] = None, wait_seconds: float = 6.0) -> bool:
    """Gracefully terminate running Antigravity desktop processes."""
    pids = is_app_running()
    if not pids:
        return True

    if log:
        log(f"Sending SIGTERM to {len(pids)} running Antigravity process(es)...")

    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            if log:
                log(f"Permission denied signaling PID {pid}")

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if not is_app_running():
            if log:
                log("Antigravity closed cleanly.")
            return True
        time.sleep(0.25)

    remaining = is_app_running()
    if remaining and log:
        log(f"Antigravity still running after {wait_seconds:.0f}s (PIDs: {remaining}).")
    return not remaining


def launch_antigravity_app(log: Optional[LogCallback] = None) -> None:
    """Launch the Antigravity Desktop App detached from this updater process."""
    candidates = [
        DEFAULT_APP_BIN,
        DEFAULT_APP_DIR / "antigravity",
        DEFAULT_APP_DIR / "antigravity-app",
    ]
    executable = next((p for p in candidates if p.exists() and os.access(p, os.X_OK)), None)
    if not executable:
        raise FileNotFoundError(
            "Antigravity executable not found at /usr/local/bin/antigravity, /opt/antigravity/antigravity, or /opt/antigravity/antigravity-app"
        )

    if log:
        log(f"Launching {executable}...")

    subprocess.Popen(
        [str(executable)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )


def download_file(
    url: str,
    dest: Path,
    progress: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    log: Optional[LogCallback] = None,
) -> Path:
    """Stream-download a URL to dest with progress reporting and cancellation support."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if log:
        log(f"Downloading {url}")

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        total_header = resp.headers.get("Content-Length")
        total_bytes = int(total_header) if total_header and total_header.isdigit() else 0
        downloaded = 0
        chunk_size = 256 * 1024
        start_time = time.monotonic()

        with dest.open("wb") as out:
            while True:
                if cancel_event and cancel_event.is_set():
                    raise UpdateCancelledError("Download cancelled by user.")
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)

                if progress:
                    elapsed = max(time.monotonic() - start_time, 0.01)
                    speed_mb = (downloaded / (1024 * 1024)) / elapsed
                    if total_bytes > 0:
                        frac = min(downloaded / total_bytes, 1.0)
                        dl_mb = downloaded / (1024 * 1024)
                        tot_mb = total_bytes / (1024 * 1024)
                        progress(
                            frac * 0.75,
                            f"Downloading {dl_mb:.1f} / {tot_mb:.1f} MB ({speed_mb:.1f} MB/s)",
                        )
                    else:
                        dl_mb = downloaded / (1024 * 1024)
                        progress(0.35, f"Downloading {dl_mb:.1f} MB ({speed_mb:.1f} MB/s)")

    return dest


def _safe_extract_tar_gz(archive: Path, dest_dir: Path) -> None:
    """Safely extract a .tar.gz archive guarding against path traversal."""
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            member_path = (dest_resolved / member.name).resolve()
            if not str(member_path).startswith(str(dest_resolved) + os.sep) and member_path != dest_resolved:
                raise RuntimeError(f"Unsafe path in archive: {member.name}")
        tf.extractall(dest_resolved)


def _has_app_bundle(root: Path) -> bool:
    """Return True if root contains an Antigravity executable and resources/app.asar."""
    has_bin = (root / "antigravity").is_file() or (root / "antigravity-app").is_file()
    return has_bin and (root / "resources" / "app.asar").is_file()


def _locate_extracted_app_root(extract_dir: Path) -> Path:
    """Find the directory containing the Antigravity executable and 'resources/app.asar'."""
    if _has_app_bundle(extract_dir):
        return extract_dir

    children = [p for p in extract_dir.iterdir() if p.is_dir()]
    if len(children) == 1:
        candidate = children[0]
        if _has_app_bundle(candidate):
            return candidate

    for root_dir in extract_dir.rglob("app.asar"):
        if root_dir.parent.name == "resources":
            app_root = root_dir.parent.parent
            if _has_app_bundle(app_root):
                return app_root

    raise RuntimeError(
        "Extracted archive does not contain a valid Antigravity installation (missing antigravity/antigravity-app binary or resources/app.asar)."
    )


def update_desktop_app(
    status: ComponentStatus,
    progress: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    log: Optional[LogCallback] = None,
) -> None:
    """Download, verify, and install the Antigravity Desktop App via pkexec."""
    if not status.download_url:
        raise RuntimeError("No download URL available for Antigravity Desktop App.")

    if not HELPER_SCRIPT.is_file():
        raise FileNotFoundError(f"Privileged installer helper missing: {HELPER_SCRIPT}")

    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="app-update-", dir=STAGING_ROOT))

    try:
        archive_path = work_dir / "Antigravity.tar.gz"
        download_file(
            status.download_url,
            archive_path,
            progress=progress,
            cancel_event=cancel_event,
            log=log,
        )

        if cancel_event and cancel_event.is_set():
            raise UpdateCancelledError("Update cancelled before extraction.")

        if progress:
            progress(0.78, "Extracting Antigravity archive...")
        if log:
            log("Extracting Antigravity.tar.gz...")

        extract_dir = work_dir / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        _safe_extract_tar_gz(archive_path, extract_dir)

        app_root = _locate_extracted_app_root(extract_dir)
        if log:
            log(f"Verified extracted app bundle at {app_root}")

        if cancel_event and cancel_event.is_set():
            raise UpdateCancelledError("Update cancelled before installation.")

        if progress:
            progress(0.88, "Waiting for administrator authorization (pkexec)...")
        if log:
            log("Running privileged installer via pkexec to update /opt/antigravity...")

        pkexec_bin = shutil.which("pkexec")
        if not pkexec_bin:
            raise RuntimeError(
                "pkexec is not available. Run manually with sudo:\n"
                f"sudo {HELPER_SCRIPT} {app_root}"
            )

        proc = subprocess.run(
            [pkexec_bin, "/bin/bash", str(HELPER_SCRIPT), str(app_root)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.stdout.strip() and log:
            for line in proc.stdout.strip().splitlines():
                log(f"[installer] {line}")
        if proc.stderr.strip() and log:
            for line in proc.stderr.strip().splitlines():
                log(f"[installer stderr] {line}")

        if proc.returncode == 126 or proc.returncode == 127:
            raise UpdateCancelledError(
                "Administrator authorization was dismissed or cancelled."
            )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
            raise RuntimeError(f"Installation failed: {detail}")

        if progress:
            progress(1.0, f"Antigravity Desktop App {status.latest_version} installed!")
        if log:
            log(f"Successfully installed Antigravity Desktop App {status.latest_version}.")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _sha512_file(path: Path) -> str:
    digest = hashlib.sha512()
    with path.open("rb") as fh:
        while True:
            block = fh.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def update_cli(
    status: ComponentStatus,
    progress: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    log: Optional[LogCallback] = None,
) -> None:
    """Download, verify SHA-512, and atomically install the agy CLI binary."""
    if not status.download_url:
        raise RuntimeError("No download URL available for Antigravity CLI.")

    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="cli-update-", dir=STAGING_ROOT))

    try:
        is_tar = ".tar.gz" in status.download_url
        payload_path = work_dir / ("agy.tar.gz" if is_tar else "agy")
        download_file(
            status.download_url,
            payload_path,
            progress=progress,
            cancel_event=cancel_event,
            log=log,
        )

        if cancel_event and cancel_event.is_set():
            raise UpdateCancelledError("CLI update cancelled.")

        if status.sha512:
            if progress:
                progress(0.80, "Verifying SHA-512 checksum...")
            actual = _sha512_file(payload_path)
            if actual.lower() != status.sha512.lower():
                raise RuntimeError(
                    f"SHA-512 checksum mismatch! Expected {status.sha512[:16]}..., got {actual[:16]}..."
                )
            if log:
                log(f"SHA-512 verified ({actual[:16]}...).")

        if is_tar:
            if progress:
                progress(0.88, "Extracting agy CLI...")
            extract_dir = work_dir / "extracted"
            extract_dir.mkdir(parents=True, exist_ok=True)
            _safe_extract_tar_gz(payload_path, extract_dir)
            candidate = None
            for name in ("agy", "antigravity"):
                matches = list(extract_dir.rglob(name))
                for m in matches:
                    if m.is_file():
                        candidate = m
                        break
                if candidate:
                    break
            if not candidate:
                raise RuntimeError("Could not locate agy binary inside downloaded archive.")
            staged_bin = candidate
        else:
            staged_bin = payload_path

        target = Path(status.install_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_target = target.parent / f".agy.new.{os.getpid()}"
        shutil.copy2(staged_bin, temp_target)
        os.chmod(temp_target, 0o755)
        os.replace(temp_target, target)

        if progress:
            progress(1.0, f"Antigravity CLI {status.latest_version} installed!")
        if log:
            log(f"Installed agy {status.latest_version} to {target}.")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
