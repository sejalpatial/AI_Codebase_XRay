"""Repository loading from uploaded ZIP files, public GitHub URLs, or the sample project."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Optional

from git import GitCommandError, Repo

from utils.security import safe_extract_zip, validate_github_url


@dataclass
class LoadedRepository:
    """Metadata describing a safely loaded repository workspace."""

    root_path: Path
    repo_name: str
    source_type: str  # "zip", "github", or "sample"
    is_temp: bool
    skipped_files: int = 0
    source_label: str = ""


def _unwrap_single_root(extract_dir: Path) -> Path:
    """
    If a ZIP contains a single top-level directory (common for GitHub ZIP exports),
    return that inner directory so paths are relative to the project root.
    """
    entries = [p for p in extract_dir.iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extract_dir


def cleanup_repository(loaded: Optional[LoadedRepository]) -> None:
    """Delete temporary workspace directories created for uploaded or cloned repos."""
    if loaded is None or not loaded.is_temp:
        return

    # Temporary workspaces live inside the OS temp directory under xray_repo_*
    target = loaded.root_path
    # If unwrapped, remove the parent temp folder too.
    if target.parent.name.startswith("xray_repo_"):
        target = target.parent

    if target.exists() and target.name.startswith("xray_repo_"):
        shutil.rmtree(target, ignore_errors=True)


def load_from_zip(file_obj: BinaryIO | bytes, filename: str = "uploaded.zip") -> LoadedRepository:
    """Safely extract an uploaded ZIP archive into an isolated temporary folder."""
    temp_dir = Path(tempfile.mkdtemp(prefix="xray_repo_"))
    try:
        extracted, skipped = safe_extract_zip(file_obj, temp_dir)
        if extracted == 0:
            raise ValueError("The ZIP archive did not contain any readable project files.")
        project_root = _unwrap_single_root(temp_dir)
        clean_name = Path(filename).stem or "uploaded-repository"
        return LoadedRepository(
            root_path=project_root,
            repo_name=clean_name,
            source_type="zip",
            is_temp=True,
            skipped_files=skipped,
            source_label=f"ZIP upload ({filename})",
        )
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def load_from_github(raw_url: str) -> LoadedRepository:
    """Validate a public GitHub URL and perform a shallow, hook-disabled clone."""
    is_valid, result = validate_github_url(raw_url)
    if not is_valid:
        raise ValueError(result)

    normalized_url = result
    repo_name = normalized_url.rstrip("/").split("/")[-1]
    if repo_name.endswith(".git"):
        repo_name = repo_name[:-4]

    temp_dir = Path(tempfile.mkdtemp(prefix="xray_repo_"))
    clone_target = temp_dir / repo_name

    # Disable interactive credential prompts and git hooks safely via environment variables.
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "core.hooksPath"
    env["GIT_CONFIG_VALUE_0"] = "NUL" if os.name == "nt" else "/dev/null"

    try:
        Repo.clone_from(
            normalized_url,
            str(clone_target),
            depth=1,
            single_branch=True,
            no_checkout=False,
            env=env,
            multi_options=["--no-recurse-submodules"],
        )
        # Remove .git immediately so no repository metadata is retained or scanned.
        git_dir = clone_target / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir, ignore_errors=True)

        return LoadedRepository(
            root_path=clone_target,
            repo_name=repo_name,
            source_type="github",
            is_temp=True,
            skipped_files=0,
            source_label=f"GitHub ({normalized_url[:-4]})",
        )
    except GitCommandError as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise RuntimeError(
            "Unable to clone GitHub repository. Verify that the repository is public and reachable."
        ) from exc
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def load_sample_project() -> LoadedRepository:
    """Load the bundled sample_project directory for immediate exploration."""
    sample_dir = Path(__file__).resolve().parent / "sample_project"
    if not sample_dir.is_dir():
        raise FileNotFoundError("Bundled sample_project directory was not found.")
    return LoadedRepository(
        root_path=sample_dir,
        repo_name="sample_project",
        source_type="sample",
        is_temp=False,
        skipped_files=0,
        source_label="Bundled sample_project",
    )
