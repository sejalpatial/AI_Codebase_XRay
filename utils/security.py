"""Security validation, safe ZIP extraction, path filtering, and secret redaction."""

from __future__ import annotations

import io
import os
import re
import stat
import zipfile
from pathlib import Path
from typing import BinaryIO, Tuple
from urllib.parse import urlparse

# Hard resource limits to guard against zip bombs and oversized uploads.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB compressed upload limit
MAX_EXTRACTED_BYTES = 60 * 1024 * 1024  # 60 MB total extracted size limit
MAX_FILE_COUNT = 1000
MAX_SINGLE_FILE_BYTES = 1 * 1024 * 1024  # 1 MB per source file

# Directories ignored during extraction and scanning.
IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    ".env",
    "virtualenv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "dist",
    "build",
    "out",
    "target",
    ".next",
    ".nuxt",
    "site-packages",
    "egg-info",
    ".eggs",
    ".idea",
    ".vscode",
}

# File patterns that may contain credentials or private keys.
SENSITIVE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.test",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "credentials.json",
    "service-account.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".crt",
    ".cer",
    ".jks",
    ".keystore",
}

GITHUB_REPO_PATTERN = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})(?:\.git)?/?$"
)

# Patterns used to redact secret-like literals before displaying or prompting an LLM.
SECRET_PATTERNS = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (
        re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_AWS_KEY]",
    ),
    (
        re.compile(
            r"(?i)\b(api_key|apikey|secret_key|access_token|auth_token|password|passwd|db_password)\s*=\s*(['\"])[^'\"]{6,}\2"
        ),
        r"\1 = '[REDACTED]'",
    ),
]


def validate_github_url(raw_url: str) -> Tuple[bool, str]:
    """
    Validate that a URL points strictly to a public GitHub repository over HTTPS.

    Returns (is_valid, normalized_url_or_error_message).
    """
    if not raw_url or not isinstance(raw_url, str):
        return False, "Please enter a GitHub repository URL."

    cleaned = raw_url.strip()
    if any(ch in cleaned for ch in (" ", "\t", "\n", "\r", ";", "&", "|", "`", "$")):
        return False, "Repository URL contains disallowed whitespace or shell characters."

    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        return False, "Only public https://github.com/<owner>/<repo> URLs are permitted."

    if parsed.query or parsed.fragment or parsed.params:
        return False, "Repository URL must not include query parameters or fragments."

    match = GITHUB_REPO_PATTERN.match(cleaned)
    if not match:
        return False, "URL must match https://github.com/<owner>/<repository>."

    owner, repo = match.group(1), match.group(2)
    if owner in {".", ".."} or repo in {".", "..", ".git"}:
        return False, "Invalid GitHub owner or repository name."

    repo_clean = repo[:-4] if repo.endswith(".git") else repo
    normalized = f"https://github.com/{owner}/{repo_clean}.git"
    return True, normalized


def is_ignored_path(rel_path: str | Path) -> bool:
    """Return True if any directory segment or filename should be ignored."""
    parts = Path(rel_path).parts
    for part in parts[:-1]:
        lowered = part.lower()
        if lowered in IGNORED_DIRS or lowered.endswith(".egg-info"):
            return True
    name = parts[-1].lower() if parts else ""
    if name in IGNORED_DIRS:
        return True
    return is_sensitive_file(name)


def is_sensitive_file(filename: str) -> bool:
    """Return True if a filename looks like a credential, key, or environment file."""
    lowered = Path(filename).name.lower()
    if lowered in SENSITIVE_FILENAMES:
        return True
    if lowered.startswith(".env.") and not lowered.endswith(".example"):
        return True
    _, ext = os.path.splitext(lowered)
    return ext in SENSITIVE_EXTENSIONS


def sanitize_display_path(path: Path, root: Path) -> str:
    """Convert an absolute path inside root into a safe, repo-relative POSIX string."""
    try:
        rel = path.resolve().relative_to(root.resolve())
        return rel.as_posix()
    except ValueError:
        return path.name


def redact_secrets(text: str) -> str:
    """Replace common secret or token literals in source snippets with placeholders."""
    if not text:
        return ""
    sanitized = text
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def _is_symlink_zipinfo(info: zipfile.ZipInfo) -> bool:
    """Detect POSIX symlinks stored inside a ZIP archive."""
    unix_mode = info.external_attr >> 16
    return stat.S_ISLNK(unix_mode)


def safe_extract_zip(
    file_obj: BinaryIO | bytes,
    dest_dir: Path,
    max_upload_bytes: int = MAX_UPLOAD_BYTES,
    max_extracted_bytes: int = MAX_EXTRACTED_BYTES,
    max_files: int = MAX_FILE_COUNT,
) -> Tuple[int, int]:
    """
    Safely extract a ZIP archive into dest_dir while guarding against:
    - Path traversal (Zip Slip)
    - Symlink attacks
    - Oversized uploads / zip bombs
    - Ignored/cache/sensitive files

    Returns (extracted_file_count, skipped_file_count).
    """
    if isinstance(file_obj, (bytes, bytearray)):
        raw_bytes = bytes(file_obj)
    else:
        raw_bytes = file_obj.read(max_upload_bytes + 1)

    if len(raw_bytes) > max_upload_bytes:
        raise ValueError(
            f"ZIP archive exceeds the {max_upload_bytes // (1024 * 1024)} MB upload limit."
        )

    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    extracted = 0
    skipped = 0
    total_bytes = 0

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_files * 3:
            raise ValueError("ZIP archive contains too many entries.")

        for info in infos:
            if info.is_dir():
                continue

            if _is_symlink_zipinfo(info):
                skipped += 1
                continue

            member_name = info.filename.replace("\\", "/")
            if member_name.startswith("/") or ":" in member_name.split("/")[0]:
                raise ValueError("ZIP archive contains an unsafe absolute path.")

            parts = [p for p in member_name.split("/") if p and p != "."]
            if not parts or any(p == ".." for p in parts):
                raise ValueError("ZIP archive contains a path traversal entry ('..').")

            if is_ignored_path(Path(*parts)):
                skipped += 1
                continue

            if extracted >= max_files:
                raise ValueError(f"ZIP archive exceeds the maximum limit of {max_files} files.")

            if info.file_size > MAX_SINGLE_FILE_BYTES * 5:
                skipped += 1
                continue

            target_path = (dest_resolved / Path(*parts)).resolve()
            if not target_path.is_relative_to(dest_resolved):
                raise ValueError("ZIP entry escaped the destination directory.")

            target_path.parent.mkdir(parents=True, exist_ok=True)

            with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                remaining_for_entry = MAX_SINGLE_FILE_BYTES * 5
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    remaining_for_entry -= len(chunk)
                    if total_bytes > max_extracted_bytes:
                        raise ValueError("Extracted ZIP contents exceed the total size limit.")
                    if remaining_for_entry < 0:
                        raise ValueError("A single file in the ZIP archive is too large.")
                    dst.write(chunk)

            extracted += 1

    return extracted, skipped
