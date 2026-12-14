"""Searchable tree-structured File Explorer and AI File Explanation view."""

from __future__ import annotations

from typing import Dict, Optional

import streamlit as st

from ai_explainer import explain_file
from graph_builder import DependencyGraphData
from risk_analyzer import FileRiskReport
from scanner import ScanResult
from utils.helpers import build_file_tree, flatten_tree_lines, format_bytes


def render_file_explorer(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
    selected_model: Optional[str],
) -> None:
    """Render the searchable repository tree and per-file AST + AI explanation."""
    st.markdown(
        '<div class="xray-section-label">03 / FILE EXPLORER & AI EXPLANATION</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Browse and filter every detected file in a folder tree. Selecting a file inspects its extracted functions, '
        'classes, local/external imports, incoming dependents, and generates a plain-English explanation via your local '
        'Ollama model (or deterministic static analysis when Ollama is unavailable).'
        '</div>',
        unsafe_allow_html=True,
    )

    all_paths = sorted(scan.files.keys())
    if not all_paths:
        st.info("No files were detected in the scanned repository.")
        return

    tree_col, detail_col = st.columns([0.95, 1.55], gap="large")

    with tree_col:
        st.markdown('<div class="xray-subsection-title">Repository Tree</div>', unsafe_allow_html=True)
        query = st.text_input(
            "Filter files",
            placeholder="Search by file name or path...",
            label_visibility="collapsed",
            key="explorer_filter",
        ).strip().lower()

        filtered_paths = [p for p in all_paths if query in p.lower()] if query else all_paths
        if not filtered_paths:
            st.caption("No matching files found.")
            return

        tree_dict = build_file_tree(filtered_paths)
        flat_rows = flatten_tree_lines(tree_dict)
        tree_preview_lines = []
        for label, rel, is_dir in flat_rows[:140]:
            depth = rel.count("/")
            indent = "  " * depth
            if is_dir:
                tree_preview_lines.append(f"{indent}{label}/")
            else:
                rec = scan.files[rel]
                tag = "" if rec.supported else " [unsupported]"
                tree_preview_lines.append(f"{indent}{label}{tag}")

        default_idx = 0
        if "selected_file" in st.session_state and st.session_state["selected_file"] in filtered_paths:
            default_idx = filtered_paths.index(st.session_state["selected_file"])

        selected_path = st.selectbox(
            "Select file to inspect",
            options=filtered_paths,
            index=default_idx,
            key="explorer_selected_file",
        )
        st.session_state["selected_file"] = selected_path

        st.markdown(
            f'<pre class="xray-tree-pre">{chr(10).join(tree_preview_lines)}</pre>',
            unsafe_allow_html=True,
        )

    with detail_col:
        rec = scan.files[selected_path]
        risk = risk_reports.get(selected_path)
        dependents = (
            sorted(graph_data.graph.predecessors(selected_path))
            if selected_path in graph_data.graph
            else []
        )

        st.markdown(
            f'<div class="xray-file-header">{rec.name}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="xray-mono-sub">{rec.path} · {format_bytes(rec.size_bytes)} · '
            f'{rec.line_count} lines · {rec.language} ({rec.parser_used})</div>',
            unsafe_allow_html=True,
        )

        if rec.parse_error:
            st.warning(f"Syntax error encountered while parsing: {rec.parse_error}")
        elif not rec.supported and rec.unsupported_reason:
            st.caption(rec.unsupported_reason)

        st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

        dep_c1, dep_c2 = st.columns(2, gap="medium")
        with dep_c1:
            st.markdown('<div class="xray-micro-label">Files It Depends On (Outgoing)</div>', unsafe_allow_html=True)
            if rec.local_dependencies:
                for d in rec.local_dependencies:
                    st.markdown(f"- `{d}`")
            else:
                st.caption("None")

            st.markdown('<div class="xray-micro-label" style="margin-top:12px;">External / Stdlib Imports</div>', unsafe_allow_html=True)
            if rec.external_imports:
                st.markdown(", ".join(f"`{e}`" for e in rec.external_imports[:16]))
            else:
                st.caption("None")

        with dep_c2:
            st.markdown('<div class="xray-micro-label">Files Depending On It (Incoming)</div>', unsafe_allow_html=True)
            if dependents:
                for d in dependents:
                    st.markdown(f"- `{d}`")
            else:
                st.caption("None")

            if risk:
                st.markdown('<div class="xray-micro-label" style="margin-top:12px;">Change Risk Classification</div>', unsafe_allow_html=True)
                st.markdown(f"**{risk.risk_level}** (score {risk.risk_score:.1f}/100 · {risk.importance_role})")

        st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

        sym_c1, sym_c2 = st.columns(2, gap="medium")
        with sym_c1:
            st.markdown(f'<div class="xray-micro-label">Functions ({len(rec.functions)})</div>', unsafe_allow_html=True)
            if rec.functions:
                for fn in rec.functions:
                    ret = f" -> {fn.returns}" if fn.returns else ""
                    prefix = "async " if fn.is_async else ""
                    st.markdown(f"- `{prefix}{fn.name}({', '.join(fn.args)}){ret}` · L{fn.lineno}")
            else:
                st.caption("No top-level functions detected.")

        with sym_c2:
            st.markdown(f'<div class="xray-micro-label">Classes ({len(rec.classes)})</div>', unsafe_allow_html=True)
            if rec.classes:
                for cls in rec.classes:
                    bases = f"({', '.join(cls.bases)})" if cls.bases else ""
                    methods = f" — methods: {', '.join(cls.methods)}" if cls.methods else ""
                    st.markdown(f"- `{cls.name}{bases}` · L{cls.lineno}{methods}")
            else:
                st.caption("No classes detected.")

        st.markdown('<hr class="xray-divider">', unsafe_allow_html=True)

        st.markdown('<div class="xray-subsection-title">File Explanation</div>', unsafe_allow_html=True)
        cache_key = f"explain::{scan.repo_name}::{selected_path}::{selected_model or 'rule'}"

        col_btn, col_note = st.columns([0.35, 0.65])
        with col_btn:
            regenerate = st.button("Regenerate Explanation", key=f"regen_{selected_path}")
        if cache_key not in st.session_state or regenerate:
            with st.spinner("Generating explanation..."):
                st.session_state[cache_key] = explain_file(
                    selected_path,
                    scan,
                    graph_data,
                    risk_report=risk,
                    model_name=selected_model,
                )

        explanation = st.session_state[cache_key]
        with col_note:
            st.caption(explanation.status_note)

        st.markdown(explanation.full_markdown)

        if rec.content_preview:
            with st.expander("View redacted source preview (read-only)"):
                lang_hint = "python" if rec.extension == ".py" else ""
                st.code(rec.content_preview[:6000], language=lang_hint)
