"""General formatting and file-reading helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List


def format_bytes(size_bytes: int) -> str:
    """Format a byte count into a concise human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def safe_read_text(path: Path, max_bytes: int = 1024 * 1024) -> tuple[str, bool]:
    """
    Safely read a file as text without executing it.

    Returns (text_content, is_binary).
    """
    raw = path.read_bytes()[:max_bytes]
    if b"\x00" in raw[:4096]:
        return "", True

    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return raw.decode(encoding), False
        except UnicodeDecodeError:
            continue

    return raw.decode("utf-8", errors="replace"), False


def build_file_tree(paths: List[str]) -> Dict:
    """
    Build a nested dictionary tree from a list of POSIX relative file paths.

    Directories map to nested dicts; files map to None.
    """
    tree: Dict = {}
    for rel_path in sorted(paths):
        parts = [p for p in rel_path.split("/") if p]
        cursor = tree
        for part in parts[:-1]:
            if part not in cursor or not isinstance(cursor[part], dict):
                cursor[part] = {}
            cursor = cursor[part]
        if parts:
            cursor[parts[-1]] = None
    return tree


def flatten_tree_lines(tree: Dict, prefix: str = "") -> List[tuple[str, str, bool]]:
    """
    Flatten a nested tree dict into display rows:
    [(display_label, full_rel_path, is_dir), ...]
    """
    rows: List[tuple[str, str, bool]] = []
    # Sort directories before files at each level for clean explorer readability.
    items = sorted(tree.items(), key=lambda kv: (kv[1] is None, kv[0].lower()))
    for name, subtree in items:
        rel_path = f"{prefix}/{name}" if prefix else name
        if isinstance(subtree, dict):
            rows.append((name, rel_path, True))
            rows.extend(flatten_tree_lines(subtree, rel_path))
        else:
            rows.append((name, rel_path, False))
    return rows
