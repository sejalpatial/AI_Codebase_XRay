"""Change Risk Analyzer view with dark-monochrome distribution chart and detailed breakdown."""

from __future__ import annotations

from typing import Dict

import plotly.graph_objects as go
import streamlit as st

from risk_analyzer import FileRiskReport


def render_risk_analyzer(risk_reports: Dict[str, FileRiskReport]) -> None:
    """Render the Change Risk Analyzer section with transparent scoring explanations."""
    st.markdown(
        '<div class="xray-section-label">04 / CHANGE RISK ANALYZER</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Scores each module from 0–100 based on how many files depend on it, dependency chain depth, graph centrality, '
        'architectural role, and circular imports. High risk does not mean bad code—it means changes here have a wide '
        'blast radius and require extra testing.'
        '</div>',
        unsafe_allow_html=True,
    )

    if not risk_reports:
        st.info("No dependency graph nodes available to score.")
        return

    ordered = sorted(risk_reports.values(), key=lambda r: (-r.risk_score, r.path))
    high_cnt = sum(1 for r in ordered if r.risk_level == "High")
    med_cnt = sum(1 for r in ordered if r.risk_level == "Medium")
    low_cnt = sum(1 for r in ordered if r.risk_level == "Low")

    cols = st.columns(4)
    for col, (lbl, val) in zip(
        cols,
        [
            ("Evaluated Modules", str(len(ordered))),
            ("High Risk", str(high_cnt)),
            ("Medium Risk", str(med_cnt)),
            ("Low Risk", str(low_cnt)),
        ],
    ):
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

    top_items = ordered[:12]
    fig = go.Figure(
        go.Bar(
            x=[r.risk_score for r in top_items],
            y=[r.path for r in top_items],
            orientation="h",
            marker=dict(
                color=[
                    "#F4F4F5" if r.risk_level == "High" else ("#A1A1AA" if r.risk_level == "Medium" else "#52525B")
                    for r in top_items
                ]
            ),
            hovertemplate="%{y}: %{x:.1f}/100<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(
            text="Module Change Risk Score (0–100)",
            font=dict(size=12, color="#A1A1AA", family="Inter, system-ui, sans-serif"),
            x=0,
            xanchor="left",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=0, r=20, t=34, b=16),
        height=max(220, min(420, 34 * len(top_items) + 60)),
        xaxis=dict(
            range=[0, 100],
            showgrid=True,
            gridcolor="#222226",
            zerolinecolor="#3F3F46",
            tickfont=dict(size=11, color="#A1A1AA"),
        ),
        yaxis=dict(
            autorange="reversed",
            tickfont=dict(size=11, color="#F4F4F5", family="JetBrains Mono, monospace"),
        ),
        font=dict(color="#F4F4F5", family="Inter, system-ui, sans-serif"),
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

    level_filter = st.radio(
        "Filter by risk level",
        options=["All", "High", "Medium", "Low"],
        horizontal=True,
        key="risk_level_filter",
    )

    shown = [r for r in ordered if level_filter == "All" or r.risk_level == level_filter]
    for item in shown:
        tag_cls = (
            "xray-tag-high"
            if item.risk_level == "High"
            else ("xray-tag-med" if item.risk_level == "Medium" else "xray-tag-low")
        )
        reasons_html = "".join(f"<li>{reason}</li>" for reason in item.reasons)
        st.markdown(
            f"""
            <div class="xray-row-item">
                <div class="xray-row-head">
                    <span class="xray-mono-path">{item.path}</span>
                    <span class="xray-tag {tag_cls}">{item.risk_level.upper()} · {item.risk_score:.1f}</span>
                </div>
                <div class="xray-row-meta">
                    Direct dependents: {item.dependent_count} · Transitive dependents: {item.transitive_dependents} ·
                    Depth: {item.dependency_depth} · Centrality: {item.centrality:.3f} · Role: {item.importance_role}
                </div>
                <div class="xray-row-desc">{item.summary}</div>
                <ul class="xray-reason-list">{reasons_html}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )
