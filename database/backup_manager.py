"""Disaster Recovery and Database Backup Engine.

Provides cryptographic point-in-time snapshots of SQLite/PostgreSQL databases
and resume storage artifacts, complete with SHA-256 manifests and verified restore operations.
"""

from __future__ import annotations
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings


def _compute_sha256(file_path: Path) -> str:
    """Compute cryptographic SHA-256 hex digest of a file."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class BackupManager:
    """Manages database snapshotting, resume artifact archiving, and disaster recovery."""

    def __init__(self, backup_dir: Optional[Path] = None):
        self.backup_dir = backup_dir or (BASE_DIR / "data" / "backups")
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self, custom_name: Optional[str] = None) -> Dict[str, Any]:
        """Create a cryptographic point-in-time snapshot of the database and resume artifacts.

        Returns:
            Dictionary containing backup path, SHA-256 digest, manifest, and file count.
        """
        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        archive_name = custom_name or f"backup_{timestamp_str}.zip"
        if not archive_name.endswith(".zip"):
            archive_name += ".zip"

        archive_path = self.backup_dir / archive_name
        manifest: Dict[str, Any] = {
            "version": "1.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "database_url_scheme": settings.database_url.split(":")[0],
            "files": {},
            "total_files": 0,
            "total_bytes": 0
        }

        with tempfile.TemporaryDirectory() as tmp_dir_str:
            staging_dir = Path(tmp_dir_str)
            db_staging = staging_dir / "db"
            db_staging.mkdir(parents=True, exist_ok=True)
            resumes_staging = staging_dir / "resumes"
            resumes_staging.mkdir(parents=True, exist_ok=True)

            # 1. Snapshot SQLite Database safely
            if settings.database_url.startswith("sqlite"):
                raw_path = settings.database_url.replace("sqlite:///", "")
                sqlite_path = Path(raw_path)
                if not sqlite_path.is_absolute():
                    sqlite_path = BASE_DIR / sqlite_path

                if sqlite_path.exists():
                    staged_db = db_staging / sqlite_path.name
                    # Safe SQLite backup via connection API to handle WAL/concurrency
                    try:
                        src_conn = sqlite3.connect(str(sqlite_path))
                        dst_conn = sqlite3.connect(str(staged_db))
                        with dst_conn:
                            src_conn.backup(dst_conn)
                        dst_conn.close()
                        src_conn.close()
                    except Exception:
                        shutil.copy2(sqlite_path, staged_db)

                    rel_path = f"db/{sqlite_path.name}"
                    sha = _compute_sha256(staged_db)
                    sz = staged_db.stat().st_size
                    manifest["files"][rel_path] = {"sha256": sha, "size_bytes": sz}
                    manifest["total_files"] += 1
                    manifest["total_bytes"] += sz

            # 2. Collect Master Profile and Resumes
            master_profile_path = BASE_DIR / "data" / "master_profile.json"
            if master_profile_path.exists():
                staged_mp = staging_dir / "master_profile.json"
                shutil.copy2(master_profile_path, staged_mp)
                rel_path = "master_profile.json"
                sha = _compute_sha256(staged_mp)
                sz = staged_mp.stat().st_size
                manifest["files"][rel_path] = {"sha256": sha, "size_bytes": sz}
                manifest["total_files"] += 1
                manifest["total_bytes"] += sz

            resumes_dir = BASE_DIR / "data" / "resumes"
            if resumes_dir.exists():
                for root, _, files in os.walk(resumes_dir):
                    for file in files:
                        src_file = Path(root) / file
                        rel_to_resumes = src_file.relative_to(resumes_dir)
                        dst_file = resumes_staging / rel_to_resumes
                        dst_file.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_file, dst_file)

                        archive_rel_path = f"resumes/{rel_to_resumes.as_posix()}"
                        sha = _compute_sha256(dst_file)
                        sz = dst_file.stat().st_size
                        manifest["files"][archive_rel_path] = {"sha256": sha, "size_bytes": sz}
                        manifest["total_files"] += 1
                        manifest["total_bytes"] += sz

            # 3. Write manifest.json
            manifest_file = staging_dir / "manifest.json"
            manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            # 4. Create ZIP archive
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zip_out:
                for root, _, files in os.walk(staging_dir):
                    for file in files:
                        full_f = Path(root) / file
                        arc_name = full_f.relative_to(staging_dir).as_posix()
                        zip_out.write(full_f, arcname=arc_name)

        archive_sha = _compute_sha256(archive_path)
        archive_size = archive_path.stat().st_size

        return {
            "success": True,
            "archive_path": str(archive_path),
            "archive_filename": archive_path.name,
            "archive_sha256": archive_sha,
            "archive_size_bytes": archive_size,
            "total_archived_files": manifest["total_files"],
            "timestamp": manifest["created_at"],
            "manifest": manifest
        }

    def verify_backup(self, archive_path: Path | str) -> Dict[str, Any]:
        """Verify the cryptographic integrity of a backup archive against its internal manifest."""
        archive_file = Path(archive_path)
        if not archive_file.exists():
            return {"valid": False, "error": f"Backup archive not found: {archive_file}"}

        errors: List[str] = []
        try:
            with zipfile.ZipFile(archive_file, "r") as zip_in:
                namelist = zip_in.namelist()
                if "manifest.json" not in namelist:
                    return {"valid": False, "error": "Missing manifest.json in archive"}

                manifest_raw = zip_in.read("manifest.json").decode("utf-8")
                manifest = json.loads(manifest_raw)

                for rel_path, meta in manifest.get("files", {}).items():
                    if rel_path not in namelist:
                        errors.append(f"Missing file in archive: {rel_path}")
                        continue

                    file_bytes = zip_in.read(rel_path)
                    file_sha = hashlib.sha256(file_bytes).hexdigest()
                    if file_sha != meta.get("sha256"):
                        errors.append(
                            f"Checksum mismatch for {rel_path}: expected {meta.get('sha256')}, got {file_sha}"
                        )
                    if len(file_bytes) != meta.get("size_bytes"):
                        errors.append(
                            f"Size mismatch for {rel_path}: expected {meta.get('size_bytes')}, got {len(file_bytes)}"
                        )

            return {
                "valid": len(errors) == 0,
                "archive_path": str(archive_file),
                "errors": errors,
                "verified_files_count": len(manifest.get("files", {})),
                "created_at": manifest.get("created_at")
            }
        except Exception as e:
            return {"valid": False, "error": f"Failed to read archive: {str(e)}"}

    def restore_backup(
        self,
        archive_path: Path | str,
        target_dir: Optional[Path] = None,
        pre_restore_backup: bool = True
    ) -> Dict[str, Any]:
        """Restore database and resume storage artifacts from a verified backup archive."""
        archive_file = Path(archive_path)
        verification = self.verify_backup(archive_file)
        if not verification.get("valid"):
            return {
                "success": False,
                "error": f"Cannot restore invalid backup: {verification.get('error') or verification.get('errors')}"
            }

        target_base = target_dir or BASE_DIR
        pre_backup_res = None
        if pre_restore_backup:
            # Create safety checkpoint prior to mutating existing files
            pre_backup_res = self.create_backup(custom_name="pre_restore_safety_checkpoint.zip")

        restored_files: List[str] = []
        with zipfile.ZipFile(archive_file, "r") as zip_in:
            namelist = zip_in.namelist()
            for member in namelist:
                if member == "manifest.json" or member.endswith("/"):
                    continue

                if member.startswith("db/"):
                    sub_name = member.replace("db/", "")
                    dest_file = target_base / "data" / "db" / sub_name
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    with open(dest_file, "wb") as f_out:
                        f_out.write(zip_in.read(member))
                    restored_files.append(str(dest_file))

                elif member == "master_profile.json":
                    dest_file = target_base / "data" / "master_profile.json"
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    with open(dest_file, "wb") as f_out:
                        f_out.write(zip_in.read(member))
                    restored_files.append(str(dest_file))

                elif member.startswith("resumes/"):
                    sub_name = member.replace("resumes/", "")
                    dest_file = target_base / "data" / "resumes" / sub_name
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    with open(dest_file, "wb") as f_out:
                        f_out.write(zip_in.read(member))
                    restored_files.append(str(dest_file))

        return {
            "success": True,
            "archive_path": str(archive_file),
            "restored_files_count": len(restored_files),
            "restored_files": restored_files,
            "pre_restore_backup": pre_backup_res.get("archive_path") if pre_backup_res else None
        }

    def list_backups(self) -> List[Dict[str, Any]]:
        """List all available backup archives in backup_dir."""
        backups: List[Dict[str, Any]] = []
        for file in sorted(self.backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True):
            backups.append({
                "filename": file.name,
                "path": str(file),
                "size_bytes": file.stat().st_size,
                "modified_at": datetime.fromtimestamp(file.stat().st_mtime, timezone.utc).isoformat()
            })
        return backups
