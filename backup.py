"""Backup and restore helpers (ZIP containing a consistent SQLite snapshot)."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

BACKUP_NAME_RE = re.compile(r"^backup-[A-Za-z0-9._-]+\.zip$")
REQUIRED_TABLES = {
    "users", "settings", "receipt_modes", "donation_categories",
    "counters", "receipts", "audit_log",
}
MAX_BACKUP_MEMBERS = 50_000
MAX_BACKUP_UNCOMPRESSED = 2 * 1024 * 1024 * 1024  # 2 GB safety cap


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def sqlite_snapshot(db_path: Path, dest_path: Path) -> None:
    """Write a transactionally consistent copy of the SQLite database."""
    src = sqlite3.connect(str(db_path), timeout=30)
    try:
        dst = sqlite3.connect(str(dest_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def create_backup(app, label: str = "manual") -> Path:
    """Create a ZIP backup of the database, PDFs, logos and profile photos."""
    backup_dir = Path(app.config["BACKUP_DIR"])
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = f"backup-{_timestamp()}-{label}.zip"
    target = backup_dir / name
    if target.exists():
        target = backup_dir / f"backup-{_timestamp()}-{label}-{os.getpid()}.zip"

    db_path = Path(app.config["DATABASE"])
    with tempfile.TemporaryDirectory(prefix="backup-") as tmp:
        snapshot = Path(tmp) / "receipts.db"
        sqlite_snapshot(db_path, snapshot)
        manifest = {
            "app": "donation-receipt-app",
            "version": 1,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "label": label,
        }
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(snapshot, "receipts.db")
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            for folder_key, arc_prefix in (
                ("RECEIPTS_DIR", "receipts"),
                ("LOGOS_DIR", "logos"),
                ("AVATARS_DIR", "avatars"),
            ):
                folder = Path(app.config[folder_key])
                if folder.is_dir():
                    for path in sorted(folder.iterdir()):
                        if path.is_file() and not path.name.startswith("."):
                            zf.write(path, f"{arc_prefix}/{path.name}")
    return target


def _safe_extract(zip_path: Path, dest: Path) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_BACKUP_MEMBERS:
            raise ValueError("Backup archive has too many files.")
        total_size = sum(info.file_size for info in infos)
        if total_size > MAX_BACKUP_UNCOMPRESSED:
            raise ValueError("Backup archive is too large when unpacked.")
        dest_resolved = dest.resolve()
        for info in infos:
            name = info.filename
            if name.startswith("/") or name.startswith("\\") or ".." in Path(name).parts:
                raise ValueError("Backup archive contains an unsafe path.")
            # Reject symlinks encoded in external attributes.
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Backup archive contains a symbolic link.")
            member_dest = (dest / name).resolve()
            if dest_resolved not in member_dest.parents and member_dest != dest_resolved:
                raise ValueError("Backup archive contains an unsafe path.")
        zf.extractall(dest)


def _check_extracted_db(db_file: Path) -> None:
    if not db_file.is_file():
        raise ValueError("Backup archive does not contain receipts.db.")
    conn = sqlite3.connect(str(db_file))
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError("Backup database failed the integrity check.")
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if not REQUIRED_TABLES.issubset(tables):
            raise ValueError("Backup database is missing required tables.")
    finally:
        conn.close()


def prepare_restore(zip_path: Path, extract_root: Path) -> Path:
    """Validate a backup ZIP and extract it to a fresh temp folder."""
    extract_dir = Path(tempfile.mkdtemp(prefix="restore-", dir=str(extract_root)))
    try:
        _safe_extract(Path(zip_path), extract_dir)
        _check_extracted_db(extract_dir / "receipts.db")
        return extract_dir
    except Exception:
        shutil.rmtree(extract_dir, ignore_errors=True)
        raise


def apply_restore(app, extract_dir: Path) -> None:
    """Swap the current data for the validated restore folder contents.

    The caller must close any open database connection first.
    """
    db_path = Path(app.config["DATABASE"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(db_path) + suffix)
        if sidecar.exists():
            sidecar.unlink()
    shutil.copy2(extract_dir / "receipts.db", db_path)

    for key, folder_name in (
        ("RECEIPTS_DIR", "receipts"),
        ("LOGOS_DIR", "logos"),
        ("AVATARS_DIR", "avatars"),
    ):
        target_dir = Path(app.config[key])
        source_dir = extract_dir / folder_name
        if target_dir.exists():
            shutil.rmtree(target_dir)
        if source_dir.is_dir():
            shutil.copytree(source_dir, target_dir)
        else:
            target_dir.mkdir(parents=True, exist_ok=True)


def backup_info(path: Path) -> dict:
    stat = path.stat()
    return {
        "name": path.name,
        "size": stat.st_size,
        "created": datetime.fromtimestamp(stat.st_mtime),
    }


def read_db_bytes(zip_path: Path) -> bytes:
    with zipfile.ZipFile(zip_path) as zf:
        return zf.read("receipts.db")

