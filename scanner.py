"""Static source-code scanner using Python AST and optional Tree-sitter parsers."""

from __future__ import annotations

import ast
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from utils.helpers import safe_read_text
from utils.security import (
    MAX_FILE_COUNT,
    MAX_SINGLE_FILE_BYTES,
    is_ignored_path,
    redact_secrets,
    sanitize_display_path,
)

# Standard library module names (Python 3.10+) to distinguish stdlib from local modules.
STDLIB_MODULES: Set[str] = set(getattr(sys, "stdlib_module_names", set()))

# Optional Tree-sitter support for multi-language parsing when grammars are available.
try:
    from tree_sitter import Language, Parser  # type: ignore
    import tree_sitter_javascript as ts_js  # type: ignore

    _JS_LANGUAGE = Language(ts_js.language())
    _TS_JS_AVAILABLE = True
except Exception:
    Language = None  # type: ignore
    Parser = None  # type: ignore
    _JS_LANGUAGE = None
    _TS_JS_AVAILABLE = False


EXTENSION_LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript (JSX)",
    ".mjs": "JavaScript (ESM)",
    ".ts": "TypeScript",
    ".tsx": "TypeScript (TSX)",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".cpp": "C++",
    ".h": "C/C++ Header",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".md": "Markdown",
    ".txt": "Text",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".sh": "Shell",
}


@dataclass
class FunctionInfo:
    """Extracted function or async function signature metadata."""

    name: str
    lineno: int
    args: List[str] = field(default_factory=list)
    returns: Optional[str] = None
    docstring: str = ""
    is_async: bool = False


@dataclass
class ClassInfo:
    """Extracted class metadata including base classes and methods."""

    name: str
    lineno: int
    bases: List[str] = field(default_factory=list)
    methods: List[str] = field(default_factory=list)
    docstring: str = ""


@dataclass
class ImportInfo:
    """Raw import statement captured from AST."""

    module: str
    names: List[str] = field(default_factory=list)
    level: int = 0
    lineno: int = 0
    raw: str = ""


@dataclass
class FileAnalysis:
    """Complete static analysis record for one repository file."""

    path: str  # Repo-relative POSIX path
    name: str
    extension: str
    language: str
    size_bytes: int
    line_count: int
    supported: bool
    parser_used: str  # "python-ast", "tree-sitter-js", or "unsupported"
    functions: List[FunctionInfo] = field(default_factory=list)
    classes: List[ClassInfo] = field(default_factory=list)
    imports: List[ImportInfo] = field(default_factory=list)
    local_dependencies: List[str] = field(default_factory=list)
    external_imports: List[str] = field(default_factory=list)
    module_docstring: str = ""
    parse_error: Optional[str] = None
    unsupported_reason: Optional[str] = None
    content_preview: str = ""  # Redacted text used for retrieval & AI explanations


@dataclass
class ScanResult:
    """Aggregated static scan output for an entire repository."""

    repo_name: str
    source_label: str
    files: Dict[str, FileAnalysis]  # Keyed by relative POSIX path
    total_files: int
    supported_files: int
    unsupported_files: int
    total_functions: int
    total_classes: int
    total_dependencies: int
    syntax_error_files: List[str] = field(default_factory=list)
    ignored_skipped_count: int = 0
    tree_sitter_languages: List[str] = field(default_factory=list)


def _safe_unparse(node: Optional[ast.AST]) -> Optional[str]:
    """Safely convert an AST annotation/base node into readable source text."""
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _extract_python_ast(text: str, file_record: FileAnalysis) -> None:
    """Populate functions, classes, imports, and docstrings using Python's ast module."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        line_info = f"line {exc.lineno}" if exc.lineno else "unknown line"
        file_record.parse_error = f"SyntaxError at {line_info}: {exc.msg}"
        return

    file_record.module_docstring = (ast.get_docstring(tree) or "").strip()

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [arg.arg for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
            if node.args.vararg:
                args.append(f"*{node.args.vararg.arg}")
            if node.args.kwarg:
                args.append(f"**{node.args.kwarg.arg}")
            file_record.functions.append(
                FunctionInfo(
                    name=node.name,
                    lineno=node.lineno,
                    args=args,
                    returns=_safe_unparse(node.returns),
                    docstring=(ast.get_docstring(node) or "").strip(),
                    is_async=isinstance(node, ast.AsyncFunctionDef),
                )
            )
        elif isinstance(node, ast.ClassDef):
            methods = [
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            bases = [b for b in (_safe_unparse(base) for base in node.bases) if b]
            file_record.classes.append(
                ClassInfo(
                    name=node.name,
                    lineno=node.lineno,
                    bases=bases,
                    methods=methods,
                    docstring=(ast.get_docstring(node) or "").strip(),
                )
            )

    # Walk the entire AST so imports inside functions or try/except blocks are also captured.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                file_record.imports.append(
                    ImportInfo(
                        module=alias.name,
                        names=[],
                        level=0,
                        lineno=node.lineno,
                        raw=f"import {alias.name}",
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imported_names = [alias.name for alias in node.names]
            dots = "." * node.level
            raw = f"from {dots}{mod} import {', '.join(imported_names)}"
            file_record.imports.append(
                ImportInfo(
                    module=mod,
                    names=imported_names,
                    level=node.level,
                    lineno=node.lineno,
                    raw=raw,
                )
            )


def _extract_js_tree_sitter(text: str, file_record: FileAnalysis) -> None:
    """Use Tree-sitter JavaScript parser when available to extract functions, classes, and imports."""
    if not _TS_JS_AVAILABLE or Parser is None or _JS_LANGUAGE is None:
        file_record.supported = False
        file_record.parser_used = "unsupported"
        file_record.unsupported_reason = "Tree-sitter JavaScript grammar is not installed."
        return

    try:
        parser = Parser(_JS_LANGUAGE)
        raw_bytes = text.encode("utf-8", errors="replace")
        tree = parser.parse(raw_bytes)
    except Exception as exc:
        file_record.parse_error = f"Tree-sitter parse failed: {exc}"
        return

    def node_text(node) -> str:
        return raw_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        ntype = node.type

        if ntype == "function_declaration":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                file_record.functions.append(
                    FunctionInfo(name=node_text(name_node), lineno=node.start_point[0] + 1)
                )
        elif ntype == "class_declaration":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                file_record.classes.append(
                    ClassInfo(name=node_text(name_node), lineno=node.start_point[0] + 1)
                )
        elif ntype == "import_statement":
            source_node = node.child_by_field_name("source")
            if source_node is not None:
                mod_clean = node_text(source_node).strip("'\"")
                file_record.imports.append(
                    ImportInfo(
                        module=mod_clean,
                        level=1 if mod_clean.startswith(".") else 0,
                        lineno=node.start_point[0] + 1,
                        raw=node_text(node).strip(),
                    )
                )

        # Preserve source order when pushing children onto LIFO stack.
        for child in reversed(node.children):
            stack.append(child)


def _build_python_module_index(files: Dict[str, FileAnalysis]) -> Dict[str, str]:
    """
    Map dotted Python module names (e.g. 'services.report_service', 'services')
    to repo-relative file paths (e.g. 'services/report_service.py').
    """
    index: Dict[str, str] = {}
    for rel_path, record in files.items():
        if record.extension != ".py":
            continue

        no_ext = rel_path[:-3]  # Strip ".py"
        parts = no_ext.split("/")

        if parts[-1] == "__init__":
            pkg_parts = parts[:-1]
            if pkg_parts:
                dotted = ".".join(pkg_parts)
                index.setdefault(dotted, rel_path)
                if pkg_parts[0] == "src" and len(pkg_parts) > 1:
                    index.setdefault(".".join(pkg_parts[1:]), rel_path)
        else:
            dotted = ".".join(parts)
            index.setdefault(dotted, rel_path)
            if parts[0] == "src" and len(parts) > 1:
                index.setdefault(".".join(parts[1:]), rel_path)

    return index


def _resolve_python_dependencies(files: Dict[str, FileAnalysis]) -> None:
    """Resolve local vs third-party/stdlib Python imports across all scanned files."""
    module_index = _build_python_module_index(files)

    for rel_path, record in files.items():
        if record.extension != ".py":
            continue

        # Current package parts for relative imports (e.g. 'services/report.py' -> ['services'])
        path_parts = rel_path.split("/")
        current_pkg_parts = path_parts[:-1]

        local_deps: Set[str] = set()
        external_deps: Set[str] = set()

        for imp in record.imports:
            resolved_targets: List[str] = []

            if imp.level > 0:
                # Relative import: `from . import foo` or `from ..pkg import bar`
                ascend = imp.level - 1
                if ascend <= len(current_pkg_parts):
                    base_parts = current_pkg_parts[: len(current_pkg_parts) - ascend]
                    if imp.module:
                        candidate = ".".join([*base_parts, *imp.module.split(".")])
                        if candidate in module_index:
                            resolved_targets.append(module_index[candidate])
                        for name in imp.names:
                            if name != "*":
                                sub_cand = f"{candidate}.{name}" if candidate else name
                                if sub_cand in module_index:
                                    resolved_targets.append(module_index[sub_cand])
                    else:
                        for name in imp.names:
                            if name != "*":
                                sub_cand = ".".join([*base_parts, name])
                                if sub_cand in module_index:
                                    resolved_targets.append(module_index[sub_cand])
            else:
                # Absolute import: check exact dotted module and submodule imports first.
                mod = imp.module
                if mod:
                    if mod in module_index:
                        resolved_targets.append(module_index[mod])

                    # Handle `from pkg import submodule` where `pkg.submodule` is a local module.
                    for name in imp.names:
                        if name != "*":
                            sub_mod = f"{mod}.{name}"
                            if sub_mod in module_index:
                                resolved_targets.append(module_index[sub_mod])

                    # Handle `import pkg.sub.item` where parent package/module is local.
                    if not resolved_targets and "." in mod:
                        parts = mod.split(".")
                        for i in range(len(parts) - 1, 0, -1):
                            prefix = ".".join(parts[:i])
                            if prefix in module_index:
                                resolved_targets.append(module_index[prefix])
                                break

            if resolved_targets:
                for target in resolved_targets:
                    if target != rel_path:
                        local_deps.add(target)
            else:
                top_level = imp.module.split(".")[0] if imp.module else ""
                if imp.level == 0 and top_level:
                    # Mark clearly as stdlib or external package.
                    if top_level in STDLIB_MODULES:
                        external_deps.add(f"{top_level} (stdlib)")
                    else:
                        external_deps.add(top_level)

        record.local_dependencies = sorted(local_deps)
        record.external_imports = sorted(external_deps)


def _resolve_js_dependencies(files: Dict[str, FileAnalysis]) -> None:
    """Resolve relative ES/CommonJS imports between JS files when Tree-sitter parsed them."""
    js_extensions = (".js", ".jsx", ".mjs")
    for rel_path, record in files.items():
        if record.parser_used != "tree-sitter-js":
            continue

        parent = Path(rel_path).parent
        local_deps: Set[str] = set()
        external_deps: Set[str] = set()

        for imp in record.imports:
            target = imp.module
            if target.startswith("."):
                base = (parent / target).as_posix()
                normalized_parts: List[str] = []
                for part in base.split("/"):
                    if part in ("", "."):
                        continue
                    if part == "..":
                        if normalized_parts:
                            normalized_parts.pop()
                    else:
                        normalized_parts.append(part)
                norm = "/".join(normalized_parts)

                candidates = [norm] + [f"{norm}{ext}" for ext in js_extensions] + [
                    f"{norm}/index{ext}" for ext in js_extensions
                ]
                matched = next((c for c in candidates if c in files and c != rel_path), None)
                if matched:
                    local_deps.add(matched)
            elif target:
                external_deps.add(target.split("/")[0])

        record.local_dependencies = sorted(local_deps)
        record.external_imports = sorted(external_deps)


def scan_repository(
    repo_root: Path,
    repo_name: str,
    source_label: str = "",
    ignored_skipped_count: int = 0,
) -> ScanResult:
    """
    Walk repo_root safely (without executing code), analyze supported files,
    and resolve intra-repository dependencies.
    """
    root_resolved = repo_root.resolve()
    files: Dict[str, FileAnalysis] = {}
    syntax_errors: List[str] = []
    skipped = ignored_skipped_count

    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        current_dir = Path(dirpath)
        # Prune ignored directories and symlinks in-place for speed and safety.
        kept_dirs: List[str] = []
        for d in sorted(dirnames):
            full_d = current_dir / d
            if full_d.is_symlink():
                skipped += 1
                continue
            rel_d = sanitize_display_path(full_d, root_resolved)
            if is_ignored_path(Path(rel_d) / "placeholder"):
                skipped += 1
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            full_path = current_dir / fname
            if full_path.is_symlink():
                skipped += 1
                continue

            rel_path = sanitize_display_path(full_path, root_resolved)
            if is_ignored_path(rel_path):
                skipped += 1
                continue

            if len(files) >= MAX_FILE_COUNT:
                break

            try:
                size_bytes = full_path.stat().st_size
            except OSError:
                skipped += 1
                continue

            if size_bytes > MAX_SINGLE_FILE_BYTES:
                skipped += 1
                continue

            ext = full_path.suffix.lower()
            language = EXTENSION_LANGUAGES.get(ext, "Other / Plain")

            text, is_binary = safe_read_text(full_path, max_bytes=MAX_SINGLE_FILE_BYTES)
            if is_binary:
                files[rel_path] = FileAnalysis(
                    path=rel_path,
                    name=fname,
                    extension=ext,
                    language="Binary",
                    size_bytes=size_bytes,
                    line_count=0,
                    supported=False,
                    parser_used="unsupported",
                    unsupported_reason="Binary file (AST parsing not applicable).",
                )
                continue

            redacted_text = redact_secrets(text)
            line_count = len(text.splitlines())

            record = FileAnalysis(
                path=rel_path,
                name=fname,
                extension=ext,
                language=language,
                size_bytes=size_bytes,
                line_count=line_count,
                supported=False,
                parser_used="unsupported",
                content_preview=redacted_text[:12000],
            )

            if ext == ".py":
                record.supported = True
                record.parser_used = "python-ast"
                _extract_python_ast(text, record)
                if record.parse_error:
                    syntax_errors.append(rel_path)
            elif ext in {".js", ".jsx", ".mjs"} and _TS_JS_AVAILABLE:
                record.supported = True
                record.parser_used = "tree-sitter-js"
                _extract_js_tree_sitter(text, record)
            else:
                if ext in {".js", ".jsx", ".mjs", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".cpp"}:
                    record.unsupported_reason = (
                        f"Parser for {language} is not active in this installation; file listed without AST extraction."
                    )
                else:
                    record.unsupported_reason = (
                        f"{language} file is non-Python metadata/documentation; listed for repository context."
                    )

            files[rel_path] = record

    _resolve_python_dependencies(files)
    _resolve_js_dependencies(files)

    supported_count = sum(1 for f in files.values() if f.supported)
    unsupported_count = len(files) - supported_count
    total_functions = sum(len(f.functions) for f in files.values())
    total_classes = sum(len(f.classes) for f in files.values())
    total_dependencies = sum(len(f.local_dependencies) for f in files.values())

    ts_langs = ["JavaScript (Tree-sitter)"] if _TS_JS_AVAILABLE else []

    return ScanResult(
        repo_name=repo_name,
        source_label=source_label,
        files=files,
        total_files=len(files),
        supported_files=supported_count,
        unsupported_files=unsupported_count,
        total_functions=total_functions,
        total_classes=total_classes,
        total_dependencies=total_dependencies,
        syntax_error_files=syntax_errors,
        ignored_skipped_count=skipped,
        tree_sitter_languages=ts_langs,
    )
