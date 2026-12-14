"""Ask Your Repository chat interface powered by retrieval + local Ollama."""

from __future__ import annotations

from typing import Dict, Optional

import streamlit as st

from chatbot import answer_repository_question
from graph_builder import DependencyGraphData
from risk_analyzer import FileRiskReport
from scanner import ScanResult

EXAMPLE_QUESTIONS = [
    "Where is the login function?",
    "Which files connect to the database?",
    "Explain the main execution flow.",
    "Which file should I understand first?",
    "What happens if I modify utils.py?",
    "Where is authentication handled?",
]


def render_chat_interface(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
    selected_model: Optional[str],
) -> None:
    """Render the retrieval-grounded repository Q&A chat interface."""
    st.markdown(
        '<div class="xray-section-label">06 / ASK YOUR REPOSITORY</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Ask natural-language questions about the codebase. Instead of sending the entire project to the model, '
        'Codebase X-Ray retrieves only the most relevant files, symbols, and dependency edges and cites exact paths.'
        '</div>',
        unsafe_allow_html=True,
    )

    mode_label = (
        f"Local Ollama model: `{selected_model}` (retrieval-grounded)"
        if selected_model
        else "Rule-based retrieval mode (Ollama unavailable — showing evidence directly from AST and graph)"
    )
    st.caption(mode_label)

    st.markdown('<div class="xray-micro-label">Suggested Questions</div>', unsafe_allow_html=True)
    btn_cols = st.columns(3)
    queued_prompt = None
    for idx, q_text in enumerate(EXAMPLE_QUESTIONS):
        with btn_cols[idx % 3]:
            if st.button(q_text, key=f"example_q_{idx}", width="stretch"):
                queued_prompt = q_text

    st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)

    history_key = f"chat_history::{scan.repo_name}"
    if history_key not in st.session_state:
        st.session_state[history_key] = []

    col_clear, _ = st.columns([0.2, 0.8])
    with col_clear:
        if st.session_state[history_key] and st.button("Clear Conversation"):
            st.session_state[history_key] = []
            st.rerun()

    user_input = st.chat_input("Ask a question about files, functions, architecture, or impact...")
    prompt = queued_prompt or user_input

    if prompt:
        with st.spinner("Retrieving relevant repository context..."):
            result = answer_repository_question(
                prompt,
                scan,
                graph_data,
                risk_reports,
                model_name=selected_model,
            )
        st.session_state[history_key].append(
            {
                "question": prompt,
                "answer": result.answer,
                "retrieved_files": result.retrieved_files,
                "evidence_summary": result.evidence_summary,
            }
        )

    history = st.session_state[history_key]
    if not history:
        st.markdown(
            '<div class="xray-muted-note">Select a suggested question above or ask your own question below. '
            'Only the most relevant files and dependency links are retrieved for each query.</div>',
            unsafe_allow_html=True,
        )
        return

    for turn in history:
        st.markdown(f"**Question:** {turn['question']}")
        st.markdown(turn["answer"])
        if turn["retrieved_files"]:
            st.caption(f"Retrieved context: {', '.join(turn['retrieved_files'])}")
        st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)
