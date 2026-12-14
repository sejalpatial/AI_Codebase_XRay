"""Main Streamlit entry point for AI Codebase X-Ray."""

from __future__ import annotations

import streamlit as st

from ai_explainer import check_ollama_status
from components.chat_interface import render_chat_interface
from components.dashboard import render_dashboard
from components.dependency_graph import render_dependency_graph
from components.file_explorer import render_file_explorer
from components.impact_view import render_impact_analysis
from components.risk_view import render_risk_analyzer
from graph_builder import build_dependency_graph
from repository_loader import (
    LoadedRepository,
    cleanup_repository,
    load_from_github,
    load_from_zip,
    load_sample_project,
)
from risk_analyzer import analyze_risk
from scanner import scan_repository

st.set_page_config(
    page_title="AI Codebase X-Ray",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Dark obsidian-charcoal monochrome CSS (Linear / Vercel / Swiss editorial) — zero color accents, zero cards.
MONOCHROME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

:root {
    --bg: #0C0C0E;
    --surface: #141417;
    --surface-hover: #1C1C20;
    --ink: #F4F4F5;
    --ink-secondary: #D4D4D8;
    --ink-muted: #A1A1AA;
    --border: #27272A;
    --border-strong: #F4F4F5;
}

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    color: var(--ink);
    background-color: var(--bg);
}

.stApp {
    background-color: #0C0C0E;
    color: #F4F4F5;
}

.block-container {
    max-width: 1220px;
    padding-top: 2.1rem;
    padding-bottom: 4rem;
}

header[data-testid="stHeader"] {
    background: transparent;
}

/* Typography & Editorial Structure */
.xray-brand-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 12px;
    padding-bottom: 14px;
    border-bottom: 1px solid #3F3F46;
    margin-bottom: 16px;
}

.xray-title {
    font-size: 1.6rem;
    font-weight: 600;
    letter-spacing: -0.03em;
    color: #FAFAFA;
    margin: 0;
}

.xray-subtitle {
    font-size: 0.84rem;
    color: #A1A1AA;
    font-family: 'JetBrains Mono', monospace;
}

.xray-lead {
    font-size: 0.88rem;
    color: #A1A1AA;
    line-height: 1.55;
    margin-bottom: 12px;
}

.xray-section-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.72rem;
    letter-spacing: 0.1em;
    color: #A1A1AA;
    text-transform: uppercase;
    margin-top: 0.4rem;
    margin-bottom: 0.55rem;
}

.xray-feature-guide {
    font-size: 0.88rem;
    color: #A1A1AA;
    line-height: 1.6;
    margin-bottom: 1.25rem;
    max-width: 900px;
}

.xray-subsection-title {
    font-size: 0.98rem;
    font-weight: 600;
    color: #F4F4F5;
    letter-spacing: -0.01em;
    margin-bottom: 0.6rem;
}

.xray-micro-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #8E8E93;
    margin-bottom: 0.4rem;
}

/* Open KPI typography (no boxes/cards) */
.xray-kpi {
    padding: 4px 0 8px 0;
}

.xray-kpi-label {
    font-size: 0.74rem;
    color: #A1A1AA;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    margin-bottom: 4px;
}

.xray-kpi-value {
    font-size: 2.05rem;
    font-weight: 600;
    line-height: 1.1;
    letter-spacing: -0.03em;
    font-variant-numeric: tabular-nums;
    color: #FAFAFA;
}

.xray-kpi-sub {
    font-size: 0.76rem;
    color: #8E8E93;
    margin-top: 4px;
}

/* Hairline dividers */
.xray-divider {
    border: none;
    border-top: 1px solid #27272A;
    margin: 1.4rem 0;
}

.xray-divider-subtle {
    border: none;
    border-top: 1px solid #1E1E22;
    margin: 1rem 0;
}

/* Editorial list rows (open layout, bottom hairline only) */
.xray-row-item {
    padding: 12px 0;
    border-bottom: 1px solid #1E1E22;
}

.xray-row-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
}

.xray-mono-path {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.86rem;
    font-weight: 500;
    color: #FAFAFA;
}

.xray-mono-sub {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    color: #A1A1AA;
    margin-top: 2px;
}

.xray-file-header {
    font-size: 1.35rem;
    font-weight: 600;
    letter-spacing: -0.02em;
    color: #FAFAFA;
}

.xray-row-meta {
    font-size: 0.78rem;
    color: #8E8E93;
    margin-top: 3px;
}

.xray-row-desc {
    font-size: 0.86rem;
    color: #D4D4D8;
    margin-top: 6px;
    line-height: 1.5;
}

.xray-reason-list {
    margin: 6px 0 0 18px;
    padding: 0;
    font-size: 0.82rem;
    color: #A1A1AA;
    line-height: 1.5;
}

/* Monochrome risk tags */
.xray-tag {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.68rem;
    padding: 2px 7px;
    border-radius: 2px;
    letter-spacing: 0.05em;
}
.xray-tag-high { background: #F4F4F5; color: #0C0C0E; font-weight: 600; }
.xray-tag-med { background: #27272A; color: #E4E4E7; border: 1px solid #3F3F46; }
.xray-tag-low { background: #141417; color: #A1A1AA; border: 1px solid #27272A; }

.xray-muted-note {
    font-size: 0.86rem;
    color: #A1A1AA;
    padding: 8px 0;
}

.xray-tree-pre {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.78rem;
    line-height: 1.55;
    color: #D4D4D8;
    background: #141417;
    border-left: 2px solid #3F3F46;
    padding: 10px 12px;
    max-height: 420px;
    overflow: auto;
    margin-top: 10px;
}

.xray-status-strip {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.76rem;
    color: #A1A1AA;
    padding: 6px 0;
}

/* Override Streamlit buttons, inputs, radios, expanders, alerts to dark monochrome */
.stButton > button {
    background-color: #141417;
    color: #F4F4F5;
    border: 1px solid #27272A;
    border-radius: 3px;
    font-size: 0.84rem;
    font-weight: 500;
    padding: 0.42rem 0.9rem;
    box-shadow: none !important;
    transition: border-color 0.15s ease, background-color 0.15s ease;
}
.stButton > button:hover {
    border-color: #71717A;
    background-color: #1E1E24;
    color: #FAFAFA;
}
.stButton > button[kind="primary"] {
    background-color: #F4F4F5;
    color: #0C0C0E;
    border: 1px solid #F4F4F5;
}
.stButton > button[kind="primary"]:hover {
    background-color: #D4D4D8;
    border-color: #D4D4D8;
    color: #0C0C0E;
}

div[data-baseweb="input"] > div,
div[data-baseweb="select"] > div,
div[data-baseweb="textarea"] > div,
section[data-testid="stFileUploaderDropzone"] {
    border-radius: 3px !important;
    border-color: #27272A !important;
    background-color: #141417 !important;
    color: #F4F4F5 !important;
    box-shadow: none !important;
}
div[data-baseweb="input"] input,
div[data-baseweb="textarea"] textarea {
    color: #F4F4F5 !important;
}
div[data-baseweb="input"]:focus-within > div,
div[data-baseweb="select"]:focus-within > div {
    border-color: #F4F4F5 !important;
}

/* Expander styling */
details[data-testid="stExpander"] {
    background-color: #111114 !important;
    border: 1px solid #27272A !important;
    border-radius: 3px !important;
}
details[data-testid="stExpander"] summary {
    color: #F4F4F5 !important;
}

/* Radio navigation */
div[role="radiogroup"] label {
    color: #D4D4D8 !important;
}

/* Monochrome alerts / info / warnings / errors */
div[data-testid="stAlert"],
div[data-testid="stAlert"] > div,
div[data-testid="stNotification"],
[data-baseweb="notification"] {
    background-color: #141417 !important;
    color: #F4F4F5 !important;
}
div[data-testid="stAlert"] {
    border: 1px solid #27272A !important;
    border-left: 3px solid #F4F4F5 !important;
    border-radius: 2px !important;
}
div[data-testid="stAlert"] p,
div[data-testid="stAlert"] span,
div[data-testid="stAlert"] svg {
    color: #F4F4F5 !important;
    fill: #F4F4F5 !important;
}

/* Chat input bar */
div[data-testid="stChatInput"] {
    background-color: #141417 !important;
    border-color: #27272A !important;
}

code {
    color: #F4F4F5 !important;
    background-color: #1C1C21 !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.84em !important;
    padding: 1px 5px !important;
    border-radius: 2px !important;
}
</style>
"""


def _run_analysis(loaded: LoadedRepository) -> None:
    """Scan a loaded repository, build graph and risk models, and store results in session state."""
    previous: LoadedRepository | None = st.session_state.get("loaded_repo")
    if previous is not None and previous.root_path != loaded.root_path:
        cleanup_repository(previous)

    scan = scan_repository(
        repo_root=loaded.root_path,
        repo_name=loaded.repo_name,
        source_label=loaded.source_label,
        ignored_skipped_count=loaded.skipped_files,
    )
    graph_data = build_dependency_graph(scan)
    risk_reports = analyze_risk(scan, graph_data)

    st.session_state["loaded_repo"] = loaded
    st.session_state["scan_result"] = scan
    st.session_state["graph_data"] = graph_data
    st.session_state["risk_reports"] = risk_reports
    st.session_state.pop("selected_file", None)


def _ensure_initial_repo() -> None:
    """Load the bundled sample_project on first launch so the workspace is immediately useful."""
    if "scan_result" not in st.session_state:
        sample = load_sample_project()
        _run_analysis(sample)


def main() -> None:
    st.markdown(MONOCHROME_CSS, unsafe_allow_html=True)
    _ensure_initial_repo()

    ollama_status = check_ollama_status()

    # Editorial Header
    scan = st.session_state["scan_result"]
    st.markdown(
        f"""
        <div class="xray-brand-row">
            <h1 class="xray-title">AI Codebase X-Ray</h1>
            <div class="xray-subtitle">{scan.repo_name} · {scan.source_label}</div>
        </div>
        <div class="xray-lead">
            Understand unfamiliar repositories safely: statically scans source files, maps module dependencies,
            scores change risk, simulates edit blast radius, and answers codebase questions locally.
        </div>
        """,
        unsafe_allow_html=True,
    )

    # AI runtime & model selector bar
    status_col, model_col = st.columns([1.4, 0.8])
    with status_col:
        st.markdown(
            f'<div class="xray-status-strip">{ollama_status.message}</div>',
            unsafe_allow_html=True,
        )
    selected_model: str | None = None
    with model_col:
        if ollama_status.available:
            selected_model = st.selectbox(
                "Local Ollama Model",
                options=ollama_status.models,
                label_visibility="collapsed",
                key="selected_ollama_model",
            )
        else:
            st.markdown(
                '<div class="xray-status-strip" style="text-align:right;">Mode: Rule-Based Static Analysis</div>',
                unsafe_allow_html=True,
            )

    # Repository Loader (Section B: Upload ZIP / GitHub URL / Sample Project)
    with st.expander("Repository Source — Upload ZIP or Clone Public GitHub URL", expanded=False):
        st.caption(
            "Choose a repository to analyze: upload a project .zip archive (left), paste any public GitHub URL (middle), "
            "or reload the bundled sample project (right). Code is parsed statically via AST and never executed."
        )
        col_zip, col_gh, col_sample = st.columns([1.0, 1.2, 0.65], gap="large")

        with col_zip:
            uploaded_zip = st.file_uploader(
                "Upload Repository ZIP",
                type=["zip"],
                key="repo_zip_uploader",
            )
            if st.button("Scan Repository (ZIP)", type="primary", width="stretch"):
                if uploaded_zip is None:
                    st.warning("Please choose a .zip file first.")
                else:
                    try:
                        with st.spinner("Safely extracting and scanning ZIP archive..."):
                            loaded = load_from_zip(uploaded_zip.getvalue(), uploaded_zip.name)
                            _run_analysis(loaded)
                        st.rerun()
                    except Exception as exc:
                        st.error(f"ZIP scan failed: {exc}")

        with col_gh:
            github_url = st.text_input(
                "Public GitHub Repository URL",
                placeholder="https://github.com/owner/repository",
                key="repo_github_url",
            )
            if st.button("Scan Repository (GitHub)", type="primary", width="stretch"):
                try:
                    with st.spinner("Cloning public repository shallowly and scanning..."):
                        loaded = load_from_github(github_url)
                        _run_analysis(loaded)
                    st.rerun()
                except Exception as exc:
                    st.error(f"GitHub scan failed: {exc}")

        with col_sample:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Load Sample Project", width="stretch"):
                loaded = load_sample_project()
                _run_analysis(loaded)
                st.rerun()

    st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

    # Minimal Horizontal Navigation
    nav_sections = [
        "Dashboard",
        "Dependency Graph",
        "File Explorer",
        "Risk Analyzer",
        "Impact Analysis",
        "Ask Repository",
    ]
    active_section = st.radio(
        "Navigation",
        options=nav_sections,
        horizontal=True,
        label_visibility="collapsed",
        key="main_navigation",
    )

    st.markdown('<hr class="xray-divider">', unsafe_allow_html=True)

    scan = st.session_state["scan_result"]
    graph_data = st.session_state["graph_data"]
    risk_reports = st.session_state["risk_reports"]

    if active_section == "Dashboard":
        render_dashboard(scan, graph_data, risk_reports)
    elif active_section == "Dependency Graph":
        render_dependency_graph(scan, graph_data, risk_reports)
    elif active_section == "File Explorer":
        render_file_explorer(scan, graph_data, risk_reports, selected_model)
    elif active_section == "Risk Analyzer":
        render_risk_analyzer(risk_reports)
    elif active_section == "Impact Analysis":
        render_impact_analysis(scan, graph_data, selected_model)
    elif active_section == "Ask Repository":
        render_chat_interface(scan, graph_data, risk_reports, selected_model)


if __name__ == "__main__":
    main()
