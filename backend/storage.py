"""Private multi-user file storage manager.

Enforces user isolation: files are written to user-specific subdirectories
and access is restricted by authenticating the requesting user_id.
"""

from __future__ import annotations
import hashlib
import shutil
from pathlib import Path
from typing import Optional

from config.settings import settings


class UserStorageManager:
    """Manages isolated private file storage per user."""

    def __init__(self, base_storage_dir: Optional[Path] = None):
        self.base_dir = base_storage_dir or (settings.base_dir / "data" / "storage" / "users")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def get_user_original_dir(self, user_id: str) -> Path:
        """Get the private directory for a user's original resumes."""
        path = self.base_dir / user_id / "resumes" / "original"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_user_tailored_dir(self, user_id: str) -> Path:
        """Get the private directory for a user's tailored resumes."""
        path = self.base_dir / user_id / "resumes" / "tailored"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def store_original_resume(
        self,
        user_id: str,
        source_file_path: Path,
        file_hash: str
    ) -> Path:
        """Securely store an original resume in the user's private folder."""
        dest_dir = self.get_user_original_dir(user_id)
        dest_filename = f"{file_hash[:16]}_{source_file_path.name}"
        dest_path = dest_dir / dest_filename
        
        if not dest_path.exists():
            shutil.copy2(source_file_path, dest_path)
            
        return dest_path

    def verify_user_file_access(self, requesting_user_id: str, file_path: Path) -> bool:
        """Verify that the requesting user owns the directory where the file resides."""
        try:
            resolved_file = file_path.resolve()
            user_folder = (self.base_dir / requesting_user_id).resolve()
            # Ensure the file path starts with the user's private folder
            return str(resolved_file).startswith(str(user_folder))
        except Exception:
            return False


storage_manager = UserStorageManager()
