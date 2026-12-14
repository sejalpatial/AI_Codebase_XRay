"""Dashboard overview view displaying KPIs, structure charts, and high-risk files."""

from __future__ import annotations

from collections import Counter
from typing import Dict

import plotly.graph_objects as go
import streamlit as st

from graph_builder import DependencyGraphData
from risk_analyzer import FileRiskReport
from scanner import ScanResult
from utils.helpers import format_bytes


def _render_monochrome_bar_chart(labels: list[str], values: list[int], title: str) -> None:
    """Render a minimal dark-monochrome Plotly horizontal bar chart directly on the page."""
    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker=dict(color="#E4E4E7", line=dict(width=0)),
            hovertemplate="%{y}: %{x}<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(size=12, color="#A1A1AA", family="Inter, system-ui, sans-serif"),
            x=0,
            xanchor="left",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=0, r=16, t=34, b=16),
        height=max(200, min(360, 42 * len(labels) + 60)),
        xaxis=dict(
            showgrid=True,
            gridcolor="#222226",
            gridwidth=1,
            zeroline=True,
            zerolinecolor="#3F3F46",
            tickfont=dict(size=11, color="#A1A1AA"),
            title=None,
        ),
        yaxis=dict(
            autorange="reversed",
            showgrid=False,
            tickfont=dict(size=11, color="#F4F4F5", family="JetBrains Mono, monospace"),
            title=None,
        ),
        font=dict(color="#F4F4F5", family="Inter, system-ui, sans-serif"),
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def render_dashboard(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
) -> None:
    """Render the Overview dashboard without card boxes, using clean typography and dividers."""
    high_risk = sorted(
        [r for r in risk_reports.values() if r.risk_level == "High"],
        key=lambda r: (-r.risk_score, r.path),
    )
    medium_risk = [r for r in risk_reports.values() if r.risk_level == "Medium"]

    st.markdown(
        '<div class="xray-section-label">01 / REPOSITORY OVERVIEW</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Summarizes the entire codebase at a glance: total files discovered, AST-extracted functions and classes, '
        'local import connections between modules, and files whose modification affects the widest part of the project.'
        '</div>',
        unsafe_allow_html=True,
    )

    # Open typographic KPI row (no card borders or backgrounds).
    cols = st.columns(5)
    kpis = [
        ("Files Scanned", str(scan.total_files), f"{scan.supported_files} parsed / {scan.unsupported_files} other"),
        ("Functions", str(scan.total_functions), "AST-extracted callables"),
        ("Classes", str(scan.total_classes), "AST-extracted types"),
        ("Dependencies", str(scan.total_dependencies), f"{len(graph_data.cycles)} circular cycle(s)"),
        ("High-Risk Files", str(len(high_risk)), f"{len(medium_risk)} medium risk"),
    ]
    for col, (label, val, sub) in zip(cols, kpis):
        with col:
            st.markdown(
                f"""
                <div class="xray-kpi">
                    <div class="xray-kpi-label">{label}</div>
                    <div class="xray-kpi-value">{val}</div>
                    <div class="xray-kpi-sub">{sub}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown('<hr class="xray-divider">', unsafe_allow_html=True)

    # Project structure overview: directory & language breakdown charts.
    left_col, right_col = st.columns([1.15, 1.0], gap="large")

    with left_col:
        st.markdown('<div class="xray-subsection-title">Project Structure Overview</div>', unsafe_allow_html=True)
        dir_counts: Counter[str] = Counter()
        lang_counts: Counter[str] = Counter()
        total_bytes = 0
        for rec in scan.files.values():
            top_dir = rec.path.split("/")[0] if "/" in rec.path else "(root)"
            dir_counts[top_dir] += 1
            lang_counts[rec.language] += 1
            total_bytes += rec.size_bytes

        st.caption(
            f"Total analyzed payload: {format_bytes(total_bytes)} · "
            f"Ignored/skipped entries: {scan.ignored_skipped_count}"
        )

        top_dirs = dir_counts.most_common(8)
        if top_dirs:
            _render_monochrome_bar_chart(
                [d for d, _ in top_dirs],
                [c for _, c in top_dirs],
                "Files by Top-Level Directory",
            )

        top_langs = lang_counts.most_common(6)
        if top_langs:
            _render_monochrome_bar_chart(
                [l for l, _ in top_langs],
                [c for _, c in top_langs],
                "Detected File Types",
            )

    with right_col:
        st.markdown('<div class="xray-subsection-title">High-Risk & Core Files</div>', unsafe_allow_html=True)
        if high_risk:
            for item in high_risk[:8]:
                st.markdown(
                    f"""
                    <div class="xray-row-item">
                        <div class="xray-row-head">
                            <span class="xray-mono-path">{item.path}</span>
                            <span class="xray-tag xray-tag-high">HIGH · {item.risk_score:.0f}</span>
                        </div>
                        <div class="xray-row-meta">
                            {item.dependent_count} direct / {item.transitive_dependents} total dependents · {item.importance_role}
                        </div>
                        <div class="xray-row-desc">{item.summary}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                '<div class="xray-muted-note">No files crossed the High-risk threshold in this repository.</div>',
                unsafe_allow_html=True,
            )

        st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)
        st.markdown('<div class="xray-subsection-title">Detected Entry Points & Hubs</div>', unsafe_allow_html=True)
        entries_str = ", ".join(f"`{e}`" for e in graph_data.entry_points[:6]) or "None detected"
        hubs_str = ", ".join(f"`{h}`" for h in graph_data.hub_files[:6]) or "None detected"
        st.markdown(f"**Entry points (start reading here):** {entries_str}")
        st.markdown(f"**Hub modules (most connected):** {hubs_str}")

        if scan.syntax_error_files:
            st.markdown(
                f"**Syntax errors handled safely ({len(scan.syntax_error_files)}):** "
                + ", ".join(f"`{p}`" for p in scan.syntax_error_files[:6])
            )
