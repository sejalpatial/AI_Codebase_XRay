"""End-to-end UI tests for app.py using Streamlit's AppTest harness."""

from __future__ import annotations

import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from components.dependency_graph import _build_pyvis_html
from graph_builder import build_dependency_graph
from repository_loader import load_sample_project
from risk_analyzer import analyze_risk
from scanner import scan_repository


def test_pyvis_monochrome_graph_html_generation() -> None:
    loaded = load_sample_project()
    scan = scan_repository(loaded.root_path, loaded.repo_name, loaded.source_label)
    graph_data = build_dependency_graph(scan)
    risks = analyze_risk(scan, graph_data)

    html = _build_pyvis_html(scan, graph_data, risks)
    assert "XRAY_DETAILS" in html
    assert "xraySelectNode" in html
    assert "xrayFocusSearch" in html
    assert "xrayZoom" in html
    assert "auth.py" in html
    assert "database.py" in html


def test_streamlit_navigation_and_views() -> None:
    app_path = str(PROJECT_ROOT / "app.py")
    at = AppTest.from_file(app_path, default_timeout=20)
    at.run()

    assert not at.exception
    # Verify Dashboard rendered KPIs & sample_project header
    assert any("AI Codebase X-Ray" in m.value for m in at.markdown)

    # Switch through every navigation tab
    for section in [
        "Dependency Graph",
        "File Explorer",
        "Risk Analyzer",
        "Impact Analysis",
        "Ask Repository",
    ]:
        nav_radio = next(r for r in at.radio if r.key == "main_navigation")
        nav_radio.set_value(section).run()
        assert not at.exception, f"Exception raised in section: {section}"

    # Verify File Explorer file selection renders explanation and AST details
    nav_radio = next(r for r in at.radio if r.key == "main_navigation")
    nav_radio.set_value("File Explorer").run()
    sb = next(s for s in at.selectbox if s.key == "explorer_selected_file")
    sb.set_value("auth.py").run()
    assert not at.exception
    assert any("AuthService" in m.value for m in at.markdown)

    # Verify Ask Repository answers a suggested question
    nav_radio = next(r for r in at.radio if r.key == "main_navigation")
    nav_radio.set_value("Ask Repository").run()
    btn = next(b for b in at.button if b.key == "example_q_0")
    btn.click().run()
    assert not at.exception
    assert any("auth.py" in m.value for m in at.markdown)
