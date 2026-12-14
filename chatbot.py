"""Retrieval-augmented repository Q&A chatbot backed by local Ollama + fallback synthesis."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ai_explainer import DEFAULT_OLLAMA_URL, call_ollama_generate
from graph_builder import DependencyGraphData
from impact_analyzer import simulate_change_impact
from risk_analyzer import FileRiskReport
from scanner import ScanResult


@dataclass
class ChatAnswer:
    """Structured answer returned by the repository Q&A engine."""

    answer: str
    retrieved_files: List[str] = field(default_factory=list)
    used_ai: bool = False
    model_name: str = ""
    evidence_summary: str = ""


def _tokenize(text: str) -> List[str]:
    """Split identifiers (snake_case, camelCase, paths) into lowercase search tokens."""
    # Split camelCase boundaries before splitting non-alphanumeric characters.
    expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    tokens = re.findall(r"[A-Za-z0-9_]+", expanded.lower())
    expanded_tokens: List[str] = []
    for tok in tokens:
        expanded_tokens.append(tok)
        if "_" in tok:
            expanded_tokens.extend(part for part in tok.split("_") if len(part) > 1)
    stopwords = {
        "the", "is", "in", "at", "of", "to", "a", "an", "and", "or", "for",
        "what", "where", "which", "how", "why", "if", "when", "does", "do",
        "are", "this", "that", "with", "from", "file", "files", "code", "modify",
    }
    return [t for t in expanded_tokens if len(t) > 1 and t not in stopwords]


def _build_document_text(
    path: str,
    scan: ScanResult,
    graph_data: DependencyGraphData,
) -> str:
    """Create a searchable representation combining AST symbols, graph neighbors, and source text."""
    rec = scan.files[path]
    dependents = (
        sorted(graph_data.graph.predecessors(path))
        if path in graph_data.graph
        else []
    )
    fn_text = " ".join(
        f"{f.name} {' '.join(f.args)} {f.docstring}" for f in rec.functions
    )
    cls_text = " ".join(
        f"{c.name} {' '.join(c.methods)} {c.docstring}" for c in rec.classes
    )
    return "\n".join(
        [
            path,
            rec.module_docstring,
            fn_text,
            cls_text,
            " ".join(rec.local_dependencies),
            " ".join(dependents),
            " ".join(rec.external_imports),
            rec.content_preview[:5000],
        ]
    )


def retrieve_relevant_files(
    question: str,
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
    top_k: int = 4,
) -> List[Tuple[str, float]]:
    """
    Select the top-k most relevant files using TF-IDF scoring plus symbol,
    filename, and structural-intent boosts rather than dumping the entire repo.
    """
    if not scan.files:
        return []

    q_lower = question.lower()
    q_tokens = _tokenize(question)

    docs: Dict[str, List[str]] = {}
    df: Counter[str] = Counter()
    for path in scan.files:
        doc_tokens = _tokenize(_build_document_text(path, scan, graph_data))
        docs[path] = doc_tokens
        df.update(set(doc_tokens))

    num_docs = len(docs)
    scored: List[Tuple[str, float]] = []

    is_flow_or_start_query = any(
        kw in q_lower
        for kw in ("flow", "start", "first", "entry", "understand", "architecture", "overview")
    )

    for path, rec in scan.files.items():
        doc_tokens = docs[path]
        tf = Counter(doc_tokens)
        score = 0.0

        for tok in q_tokens:
            if tok in tf:
                idf = math.log((num_docs + 1) / (1 + df[tok])) + 1.0
                score += (1.0 + math.log(tf[tok])) * idf

        # Exact filename or path mention boost.
        if rec.name.lower() in q_lower or path.lower() in q_lower:
            score += 12.0

        # Symbol name exact match boost.
        for fn in rec.functions:
            if fn.name.lower() in q_lower or any(t in fn.name.lower() for t in q_tokens):
                score += 4.5
        for cls in rec.classes:
            if cls.name.lower() in q_lower or any(t in cls.name.lower() for t in q_tokens):
                score += 4.5

        # Boost entry points & hubs for architectural / onboarding questions.
        if is_flow_or_start_query:
            if path in graph_data.entry_points:
                score += 6.0
            if path in graph_data.hub_files:
                score += 3.5
            if risk_reports.get(path) and risk_reports[path].risk_level == "High":
                score += 2.0

        if score > 0:
            scored.append((path, round(score, 3)))

    scored.sort(key=lambda item: (-item[1], item[0]))

    # If a specific file was matched strongly, also bring in 1-hop neighbors if slots remain.
    selected = scored[:top_k]
    selected_paths = {p for p, _ in selected}
    if selected and len(selected) < top_k and selected[0][0] in graph_data.graph:
        top_path = selected[0][0]
        neighbors = list(graph_data.graph.predecessors(top_path)) + list(
            graph_data.graph.successors(top_path)
        )
        for nb in neighbors:
            if nb not in selected_paths and len(selected) < top_k:
                selected.append((nb, 0.5))
                selected_paths.add(nb)

    return selected


def _format_context_bundle(
    question: str,
    retrieved: List[Tuple[str, float]],
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
) -> str:
    """Build a bounded, grounded context prompt from retrieved files and graph metrics."""
    lines = [
        f"Repository: {scan.repo_name}",
        f"Stats: {scan.total_files} files ({scan.supported_files} parsed), {scan.total_functions} functions, {scan.total_classes} classes, {scan.total_dependencies} local dependencies.",
        f"Detected entry points: {', '.join(graph_data.entry_points) or 'None detected'}",
        f"Highly connected hub files: {', '.join(graph_data.hub_files[:5]) or 'None'}",
    ]

    # If the question mentions a specific file and asks about modifying it, attach impact data.
    q_lower = question.lower()
    if any(w in q_lower for w in ("modify", "change", "edit", "break", "affect", "impact")):
        for path in scan.files:
            name_lower = scan.files[path].name.lower()
            if path.lower() in q_lower or name_lower in q_lower:
                impact = simulate_change_impact(path, scan, graph_data)
                lines.append(
                    f"Impact simulation for `{path}`: directly affects {impact.directly_affected}, indirectly affects {impact.indirectly_affected}."
                )

    char_budget = 6500
    used_chars = 0
    for path, score in retrieved:
        rec = scan.files[path]
        dependents = (
            sorted(graph_data.graph.predecessors(path))
            if path in graph_data.graph
            else []
        )
        risk = risk_reports.get(path)
        snippet_limit = max(600, min(1800, (char_budget - used_chars) // max(1, len(retrieved))))
        fn_str = ", ".join(
            f"{f.name}({', '.join(f.args)})@L{f.lineno}" for f in rec.functions[:12]
        ) or "None"
        cls_str = ", ".join(
            f"{c.name}[{', '.join(c.methods[:6])}]@L{c.lineno}" for c in rec.classes[:8]
        ) or "None"
        block = (
            f"\n--- FILE: {path} (relevance={score}, risk={risk.risk_level if risk else 'N/A'}) ---\n"
            f"Functions: {fn_str}\n"
            f"Classes: {cls_str}\n"
            f"Imports local: {', '.join(rec.local_dependencies) or 'None'} | Imported by: {', '.join(dependents) or 'None'}\n"
            f"Code excerpt:\n{rec.content_preview[:snippet_limit]}\n"
        )
        if used_chars + len(block) > char_budget:
            break
        lines.append(block)
        used_chars += len(block)

    return "\n".join(lines)


def _rule_based_chat_answer(
    question: str,
    retrieved: List[Tuple[str, float]],
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
) -> ChatAnswer:
    """Synthesize a grounded, deterministic answer from retrieved files when Ollama is offline."""
    q_lower = question.lower()
    if not retrieved:
        return ChatAnswer(
            answer=(
                "No files in the scanned repository matched the terms in your question. "
                "This repository may not contain that feature, or it may reside in an unsupported/skipped file."
            ),
            retrieved_files=[],
            used_ai=False,
            model_name="Rule-based retrieval",
            evidence_summary="0 matching files retrieved.",
        )

    lines: List[str] = []

    # Check if user asked about modifying a specific file.
    mentioned_files = [
        p for p, _ in retrieved
        if scan.files[p].name.lower() in q_lower or p.lower() in q_lower
    ]
    if mentioned_files and any(w in q_lower for w in ("modify", "change", "edit", "affect", "impact", "happen")):
        target = mentioned_files[0]
        impact = simulate_change_impact(target, scan, graph_data)
        lines.append(impact.explanation)
        if impact.directly_affected:
            lines.append(f"- Directly affected: {', '.join(f'`{f}`' for f in impact.directly_affected)}")
        if impact.indirectly_affected:
            lines.append(f"- Indirectly affected: {', '.join(f'`{f}`' for f in impact.indirectly_affected)}")
        if impact.dependency_paths:
            lines.append("- Dependency paths:")
            for p in impact.dependency_paths[:6]:
                lines.append(f"  - `{' -> '.join(p)}`")

    elif any(w in q_lower for w in ("first", "start", "understand", "flow", "entry")):
        if graph_data.entry_points:
            lines.append(
                f"Start with the detected entry point(s): {', '.join(f'`{e}`' for e in graph_data.entry_points)}."
            )
        if graph_data.hub_files:
            lines.append(
                f"Core shared modules with the most connections: {', '.join(f'`{h}`' for h in graph_data.hub_files[:4])}."
            )
        for p, _ in retrieved[:3]:
            rec = scan.files[p]
            deps = ", ".join(f"`{d}`" for d in rec.local_dependencies) or "none"
            lines.append(
                f"- `{p}` ({len(rec.functions)} functions, {len(rec.classes)} classes) -> imports: {deps}"
            )
    else:
        lines.append("Based on retrieval over the scanned repository, here are the most relevant matches:")
        q_tokens = set(_tokenize(question))
        for path, score in retrieved:
            rec = scan.files[path]
            matched_fns = [
                f"`{f.name}()` (line {f.lineno})"
                for f in rec.functions
                if any(t in f.name.lower() for t in q_tokens)
            ]
            matched_cls = [
                f"`{c.name}` (line {c.lineno})"
                for c in rec.classes
                if any(t in c.name.lower() for t in q_tokens)
            ]
            detail_parts = []
            if matched_fns:
                detail_parts.append("functions: " + ", ".join(matched_fns[:5]))
            if matched_cls:
                detail_parts.append("classes: " + ", ".join(matched_cls[:5]))
            if not detail_parts:
                fns = ", ".join(f"`{f.name}`" for f in rec.functions[:4])
                clss = ", ".join(f"`{c.name}`" for c in rec.classes[:3])
                summary = ", ".join(x for x in (clss, fns) if x) or f"{rec.line_count} lines"
                detail_parts.append(summary)

            dependents = (
                sorted(graph_data.graph.predecessors(path))
                if path in graph_data.graph
                else []
            )
            rel_note = ""
            if dependents:
                rel_note = f" | used by: {', '.join(f'`{d}`' for d in dependents[:3])}"
            lines.append(f"- `{path}` ({'; '.join(detail_parts)}){rel_note}")

    lines.append(
        "\n_Note: Ollama AI is currently unavailable, so this response was assembled directly from retrieved AST symbols and dependency graph edges._"
    )

    return ChatAnswer(
        answer="\n".join(lines),
        retrieved_files=[p for p, _ in retrieved],
        used_ai=False,
        model_name="Rule-based retrieval",
        evidence_summary=f"Retrieved {len(retrieved)} file(s): {', '.join(p for p, _ in retrieved)}",
    )


def answer_repository_question(
    question: str,
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
    model_name: Optional[str] = None,
    ollama_url: str = DEFAULT_OLLAMA_URL,
) -> ChatAnswer:
    """
    Answer a user question about the repository using retrieval-based context selection.
    Uses local Ollama when available, with a deterministic grounded fallback.
    """
    cleaned_q = (question or "").strip()
    if not cleaned_q:
        return ChatAnswer(
            answer="Please enter a question about the scanned repository.",
            retrieved_files=[],
            used_ai=False,
        )

    retrieved = retrieve_relevant_files(cleaned_q, scan, graph_data, risk_reports, top_k=4)
    if not model_name or not retrieved:
        return _rule_based_chat_answer(cleaned_q, retrieved, scan, graph_data, risk_reports)

    context_bundle = _format_context_bundle(cleaned_q, retrieved, scan, graph_data, risk_reports)
    prompt = f"""You are AI Codebase X-Ray, a code analysis assistant helping a developer understand a repository.
Use ONLY the retrieved repository context below to answer the question.
Rules:
1. Cite exact file paths, function names, class names, and dependency relationships from the context.
2. If the retrieved repository context does NOT contain enough information to answer, clearly say: "I cannot confirm this from the scanned repository files." and explain what was checked.
3. Keep the explanation simple, clear, and beginner-friendly.

Retrieved Repository Context:
{context_bundle}

User Question:
{cleaned_q}

Answer:"""

    try:
        response_text = call_ollama_generate(prompt, model_name=model_name, base_url=ollama_url)
        if not response_text:
            return _rule_based_chat_answer(cleaned_q, retrieved, scan, graph_data, risk_reports)
        return ChatAnswer(
            answer=response_text,
            retrieved_files=[p for p, _ in retrieved],
            used_ai=True,
            model_name=model_name,
            evidence_summary=f"Context retrieved from {len(retrieved)} file(s): {', '.join(p for p, _ in retrieved)}",
        )
    except Exception:
        return _rule_based_chat_answer(cleaned_q, retrieved, scan, graph_data, risk_reports)
