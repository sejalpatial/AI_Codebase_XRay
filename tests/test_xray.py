"""Automated tests for AI Codebase X-Ray core modules and security guards."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_explainer import explain_file
from chatbot import answer_repository_question
from graph_builder import build_dependency_graph
from impact_analyzer import simulate_change_impact
from repository_loader import cleanup_repository, load_from_github, load_from_zip, load_sample_project
from risk_analyzer import analyze_risk
from scanner import scan_repository
from utils.security import redact_secrets, safe_extract_zip, validate_github_url


def test_github_clone_uses_safe_options(monkeypatch, tmp_path: Path) -> None:
    captured = {}

    def fake_clone_from(url, to_path, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        target = Path(to_path)
        target.mkdir(parents=True, exist_ok=True)
        (target / "main.py").write_text("def run():\n    return True\n", encoding="utf-8")

    monkeypatch.setattr("repository_loader.Repo.clone_from", fake_clone_from)
    loaded = load_from_github("https://github.com/sejalpatial/skill-sync")
    try:
        assert loaded.repo_name == "skill-sync"
        assert captured["url"] == "https://github.com/sejalpatial/skill-sync.git"
        assert captured["kwargs"]["multi_options"] == ["--no-recurse-submodules"]
        assert captured["kwargs"]["env"]["GIT_CONFIG_KEY_0"] == "core.hooksPath"
    finally:
        cleanup_repository(loaded)


def test_github_url_validation() -> None:
    ok, norm = validate_github_url("https://github.com/pallets/flask")
    assert ok is True
    assert norm == "https://github.com/pallets/flask.git"

    for bad in [
        "",
        "http://github.com/pallets/flask",
        "git@github.com:pallets/flask.git",
        "file:///etc/passwd",
        "https://github.com/pallets/flask?foo=bar",
        "https://github.com/pallets/flask;rm -rf /",
        "https://gitlab.com/owner/repo",
    ]:
        valid, _ = validate_github_url(bad)
        assert valid is False, f"Expected invalid URL: {bad}"


def test_zip_path_traversal_blocked(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../outside.py", "print('bad')")
    with pytest.raises(ValueError, match="traversal"):
        safe_extract_zip(buf.getvalue(), tmp_path)


def test_zip_filters_ignored_and_sensitive_files(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("demo/app.py", "def hello():\n    return 1\n")
        zf.writestr("demo/.env", "API_KEY=secret123456")
        zf.writestr("demo/node_modules/pkg/index.js", "console.log(1)")
        zf.writestr("demo/.venv/lib/site.py", "x = 1")

    loaded = load_from_zip(buf.getvalue(), "demo.zip")
    try:
        scan = scan_repository(loaded.root_path, loaded.repo_name)
        assert "app.py" in scan.files
        assert ".env" not in scan.files
        assert all("node_modules" not in p for p in scan.files)
        assert all(".venv" not in p for p in scan.files)
    finally:
        cleanup_repository(loaded)


def test_secret_redaction() -> None:
    raw = 'API_KEY = "super_secret_token_value_12345"'
    redacted = redact_secrets(raw)
    assert "super_secret_token_value_12345" not in redacted
    assert "[REDACTED]" in redacted


def test_sample_project_scan_graph_risk_impact_and_chat() -> None:
    loaded = load_sample_project()
    scan = scan_repository(loaded.root_path, loaded.repo_name, loaded.source_label)

    assert scan.total_files == 6
    assert scan.supported_files == 6
    assert scan.syntax_error_files == []
    assert "database.py" in scan.files
    assert "auth.py" in scan.files
    assert "main.py" in scan.files
    assert "services/report_service.py" in scan.files

    # Verify AST resolution avoids confusing stdlib with local modules.
    assert "utils.py" in scan.files["auth.py"].local_dependencies
    assert "database.py" in scan.files["auth.py"].local_dependencies
    assert "typing (stdlib)" in scan.files["auth.py"].external_imports

    graph_data = build_dependency_graph(scan)
    assert graph_data.graph.has_edge("main.py", "auth.py")
    assert graph_data.graph.has_edge("auth.py", "database.py")
    assert "main.py" in graph_data.entry_points

    risks = analyze_risk(scan, graph_data)
    assert risks["utils.py"].risk_level in {"High", "Medium"}
    assert risks["database.py"].risk_level in {"High", "Medium"}
    assert risks["main.py"].dependent_count == 0

    impact = simulate_change_impact("database.py", scan, graph_data)
    assert "auth.py" in impact.directly_affected
    assert "main.py" in impact.directly_affected
    assert "services/__init__.py" in impact.indirectly_affected
    assert any(p == ["main.py", "auth.py", "database.py"] for p in impact.dependency_paths)

    utils_impact = simulate_change_impact("utils.py", scan, graph_data)
    assert "database.py" in utils_impact.directly_affected
    assert "services/report_service.py" in utils_impact.indirectly_affected

    explanation = explain_file("auth.py", scan, graph_data, risks["auth.py"], model_name=None)
    assert explanation.used_ai is False
    assert "AuthService" in explanation.full_markdown

    chat_login = answer_repository_question(
        "Where is the login function?", scan, graph_data, risks, model_name=None
    )
    assert any("auth.py" in f for f in chat_login.retrieved_files)
    assert "login" in chat_login.answer.lower()

    chat_utils = answer_repository_question(
        "What happens if I modify utils.py?", scan, graph_data, risks, model_name=None
    )
    assert "database.py" in chat_utils.answer or "auth.py" in chat_utils.answer


def test_syntax_error_circular_and_unsupported_files(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import b\ndef fn_a():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import a\ndef fn_b():\n    return 2\n", encoding="utf-8")
    (tmp_path / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")

    scan = scan_repository(tmp_path, "edge_repo")
    assert "broken.py" in scan.syntax_error_files
    assert scan.files["broken.py"].parse_error is not None
    assert scan.files["README.md"].supported is False

    graph_data = build_dependency_graph(scan)
    assert len(graph_data.cycles) >= 1

    risks = analyze_risk(scan, graph_data)
    assert risks["a.py"].risk_level in {"Medium", "High"}
    assert any("circular" in r.lower() for r in risks["a.py"].reasons)
