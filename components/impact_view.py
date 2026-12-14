"""Impact Analysis simulator view showing direct, indirect, and path-level ripple effects."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from ai_explainer import call_ollama_generate
from graph_builder import DependencyGraphData
from impact_analyzer import simulate_change_impact
from scanner import ScanResult


def render_impact_analysis(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    selected_model: Optional[str],
) -> None:
    """Render the interactive Change Impact Simulator."""
    st.markdown(
        '<div class="xray-section-label">05 / CHANGE IMPACT SIMULATOR</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Pick any file to simulate what happens if you modify it. Traces reverse dependency edges to separate '
        'directly affected files (1 hop away), indirectly affected files (2+ hops away), and exact call chains.'
        '</div>',
        unsafe_allow_html=True,
    )

    graph_nodes = sorted(graph_data.graph.nodes())
    if not graph_nodes:
        st.info("No dependency graph nodes available to simulate.")
        return

    default_target = (
        graph_data.hub_files[0]
        if graph_data.hub_files and graph_data.hub_files[0] in graph_nodes
        else graph_nodes[0]
    )
    default_idx = graph_nodes.index(default_target)

    target_file = st.selectbox(
        "Select a file to simulate a change",
        options=graph_nodes,
        index=default_idx,
        key="impact_target_file",
    )

    report = simulate_change_impact(target_file, scan, graph_data)

    cols = st.columns(4)
    metrics = [
        ("Directly Affected", str(len(report.directly_affected))),
        ("Indirectly Affected", str(len(report.indirectly_affected))),
        ("Total Blast Radius", str(len(report.directly_affected) + len(report.indirectly_affected))),
        ("Upstream Imports", str(len(report.upstream_dependencies))),
    ]
    for col, (lbl, val) in zip(cols, metrics):
        with col:
            st.markdown(
                f"""
                <div class="xray-kpi">
                    <div class="xray-kpi-label">{lbl}</div>
                    <div class="xray-kpi-value">{val}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown('<hr class="xray-divider">', unsafe_allow_html=True)

    st.markdown('<div class="xray-subsection-title">Potential Impact Summary</div>', unsafe_allow_html=True)
    st.markdown(report.explanation)

    if selected_model:
        ai_key = f"impact_ai::{scan.repo_name}::{target_file}::{selected_model}"
        if st.button("Generate AI Change Review Notes", key=f"btn_{ai_key}"):
            prompt = (
                f"You are reviewing a proposed modification to `{target_file}` in `{scan.repo_name}`.\n"
                f"Directly affected files: {report.directly_affected or 'None'}.\n"
                f"Indirectly affected files: {report.indirectly_affected or 'None'}.\n"
                f"Dependency paths: {[' -> '.join(p) for p in report.dependency_paths[:8]]}.\n"
                "In 3 concise bullet points in plain English, explain what could break and what to test."
            )
            with st.spinner("Generating AI change impact notes..."):
                try:
                    st.session_state[ai_key] = call_ollama_generate(prompt, model_name=selected_model)
                except Exception:
                    st.session_state[ai_key] = "Ollama request failed; review the structural impact paths below."
        if ai_key in st.session_state:
            st.markdown(st.session_state[ai_key])

    st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown('<div class="xray-micro-label">Directly Affected Files (1 hop)</div>', unsafe_allow_html=True)
        if report.directly_affected:
            for f in report.directly_affected:
                st.markdown(f"- `{f}`")
        else:
            st.caption("None")

        st.markdown('<div class="xray-micro-label" style="margin-top:16px;">Upstream Files This File Depends On</div>', unsafe_allow_html=True)
        if report.upstream_dependencies:
            for f in report.upstream_dependencies:
                st.markdown(f"- `{f}`")
        else:
            st.caption("None")

    with c2:
        st.markdown('<div class="xray-micro-label">Indirectly Affected Files (2+ hops)</div>', unsafe_allow_html=True)
        if report.indirectly_affected:
            for f in report.indirectly_affected:
                dist = report.hop_distances.get(f, "?")
                st.markdown(f"- `{f}` (distance: {dist} hops)")
        else:
            st.caption("None")

    st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)
    st.markdown('<div class="xray-micro-label">Dependency Paths (Caller -> Target)</div>', unsafe_allow_html=True)
    if report.dependency_paths:
        for path in report.dependency_paths:
            st.markdown(f"- `{' -> '.join(path)}`")
    else:
        st.caption("No downstream dependency chains lead to this file.")
