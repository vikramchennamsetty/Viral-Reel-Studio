"""Google Drive API v3 synchronization helper for unattended GitHub Actions runs."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Any

from app.common import get_logger

logger = get_logger("drive_sync")

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def check_drive_auth_from_env(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Inspect Google Drive authentication configuration without exposing secret values."""
    src = env if env is not None else os.environ
    root_id = str(src.get("GDRIVE_ROOT_FOLDER_ID", "")).strip()
    sa_json = str(src.get("GDRIVE_SERVICE_ACCOUNT_JSON", "")).strip()
    cid = str(src.get("GDRIVE_OAUTH_CLIENT_ID", "")).strip()
    csec = str(src.get("GDRIVE_OAUTH_CLIENT_SECRET", "")).strip()
    rtok = str(src.get("GDRIVE_OAUTH_REFRESH_TOKEN", "")).strip()

    if not root_id:
        return {
            "configured": False,
            "auth_mode": None,
            "missing": ["GDRIVE_ROOT_FOLDER_ID"],
            "error": "Missing GDRIVE_ROOT_FOLDER_ID secret.",
        }

    if cid and csec and rtok:
        return {
            "configured": True,
            "auth_mode": "oauth2_refresh_token",
            "missing": [],
            "root_folder_id": root_id,
        }

    if sa_json:
        try:
            parsed = json.loads(sa_json)
            if not isinstance(parsed, dict) or not parsed.get("client_email"):
                return {
                    "configured": False,
                    "auth_mode": "service_account",
                    "missing": [],
                    "error": "GDRIVE_SERVICE_ACCOUNT_JSON is not valid Google service account credentials JSON.",
                }
        except Exception as exc:
            return {
                "configured": False,
                "auth_mode": "service_account",
                "missing": [],
                "error": f"Failed to parse GDRIVE_SERVICE_ACCOUNT_JSON: {exc}",
            }
        return {
            "configured": True,
            "auth_mode": "service_account",
            "missing": [],
            "root_folder_id": root_id,
        }

    return {
        "configured": False,
        "auth_mode": None,
        "missing": ["GDRIVE_OAUTH_CLIENT_ID", "GDRIVE_OAUTH_CLIENT_SECRET", "GDRIVE_OAUTH_REFRESH_TOKEN"],
        "error": "Configure either OAuth2 secrets (GDRIVE_OAUTH_CLIENT_ID, GDRIVE_OAUTH_CLIENT_SECRET, GDRIVE_OAUTH_REFRESH_TOKEN) or GDRIVE_SERVICE_ACCOUNT_JSON alongside GDRIVE_ROOT_FOLDER_ID.",
    }


def build_drive_service(env: dict[str, str] | None = None) -> tuple[Any, str]:
    """Build an authenticated Google Drive API v3 service from environment secrets."""
    auth_info = check_drive_auth_from_env(env)
    if not auth_info["configured"]:
        raise RuntimeError(auth_info["error"])

    try:
        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2 import service_account  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from googleapiclient.discovery import build  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Google Drive sync packages missing. Install google-api-python-client and google-auth."
        ) from exc

    src = env if env is not None else os.environ
    mode = auth_info["auth_mode"]
    if mode == "oauth2_refresh_token":
        creds = Credentials(
            token=None,
            refresh_token=src["GDRIVE_OAUTH_REFRESH_TOKEN"].strip(),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=src["GDRIVE_OAUTH_CLIENT_ID"].strip(),
            client_secret=src["GDRIVE_OAUTH_CLIENT_SECRET"].strip(),
            scopes=DRIVE_SCOPES,
        )
        creds.refresh(Request())
    else:
        sa_info = json.loads(src["GDRIVE_SERVICE_ACCOUNT_JSON"])
        creds = service_account.Credentials.from_service_account_info(sa_info, scopes=DRIVE_SCOPES)

    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    return service, str(auth_info["root_folder_id"])


class GoogleDriveSync:
    """Bi-directional Drive folder mirror for MyDrive/AI-Animated-Reel-Studio-Cloud/."""

    def __init__(self, service: Any, root_folder_id: str) -> None:
        self.service = service
        self.root_folder_id = root_folder_id

    def verify_root_access(self) -> dict[str, Any]:
        meta = (
            self.service.files()
            .get(fileId=self.root_folder_id, fields="id, name, mimeType", supportsAllDrives=True)
            .execute()
        )
        if meta.get("mimeType") != FOLDER_MIME:
            raise RuntimeError(f"GDRIVE_ROOT_FOLDER_ID ({self.root_folder_id}) is not a Drive folder.")
        return meta

    def _list_children(self, parent_id: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        q = f"'{parent_id}' in parents and trashed = false"
        while True:
            resp = (
                self.service.files()
                .list(
                    q=q,
                    fields="nextPageToken, files(id, name, mimeType, size)",
                    pageSize=200,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            items.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return items

    def ensure_subfolder(self, parent_id: str, name: str) -> str:
        for child in self._list_children(parent_id):
            if child.get("name") == name and child.get("mimeType") == FOLDER_MIME:
                return str(child["id"])
        created = (
            self.service.files()
            .create(
                body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent_id]},
                fields="id",
                supportsAllDrives=True,
            )
            .execute()
        )
        return str(created["id"])

    def ensure_path(self, rel_parts: list[str]) -> str:
        cur = self.root_folder_id
        for part in rel_parts:
            cur = self.ensure_subfolder(cur, part)
        return cur

    def _download_file(self, file_id: str, dest: Path) -> None:
        from googleapiclient.http import MediaIoBaseDownload  # type: ignore

        dest.parent.mkdir(parents=True, exist_ok=True)
        request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(buf.getvalue())
        os.replace(tmp, dest)

    def _upload_or_update_file(self, parent_id: str, local_path: Path) -> str:
        from googleapiclient.http import MediaFileUpload  # type: ignore

        existing_id: str | None = None
        for child in self._list_children(parent_id):
            if child.get("name") == local_path.name and child.get("mimeType") != FOLDER_MIME:
                existing_id = str(child["id"])
                break

        media = MediaFileUpload(str(local_path), resumable=True)
        if existing_id:
            updated = (
                self.service.files()
                .update(fileId=existing_id, media_body=media, fields="id", supportsAllDrives=True)
                .execute()
            )
            return str(updated["id"])
        created = (
            self.service.files()
            .create(
                body={"name": local_path.name, "parents": [parent_id]},
                media_body=media,
                fields="id",
                supportsAllDrives=True,
            )
            .execute()
        )
        return str(created["id"])

    def pull_state(self, local_drive_root: Path) -> dict[str, int]:
        """Pull INBOX, INBOX/_jobs, ARCHIVE, and optional ASSETS/MUSIC/SFX from Drive."""
        self.verify_root_access()
        downloaded = 0
        pull_dirs = [
            ["INBOX"],
            ["INBOX", "_jobs"],
            ["ARCHIVE"],
            ["ASSETS"],
            ["MUSIC"],
            ["SFX"],
        ]
        for parts in pull_dirs:
            folder_id = self.ensure_path(parts)
            target_dir = local_drive_root.joinpath(*parts)
            target_dir.mkdir(parents=True, exist_ok=True)
            for item in self._list_children(folder_id):
                if item.get("mimeType") == FOLDER_MIME:
                    continue
                self._download_file(str(item["id"]), target_dir / str(item["name"]))
                downloaded += 1
        return {"downloaded_files": downloaded}

    def push_outputs(self, local_drive_root: Path) -> dict[str, int]:
        """Push OUTPUT/, INBOX/_jobs/, and ARCHIVE/ changes cleanly back to Drive."""
        uploaded = 0
        sync_roots = ["OUTPUT", "INBOX", "ARCHIVE"]
        for top in sync_roots:
            local_top = local_drive_root / top
            if not local_top.exists():
                continue
            for p in sorted(local_top.rglob("*")):
                if not p.is_file() or p.name.startswith(".") or p.suffix in {".tmp", ".uploading"}:
                    continue
                rel = p.relative_to(local_drive_root)
                parent_parts = list(rel.parent.parts)
                parent_id = self.ensure_path(parent_parts)
                self._upload_or_update_file(parent_id, p)
                uploaded += 1
        return {"uploaded_files": uploaded}
