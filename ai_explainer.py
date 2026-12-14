"""Local Ollama integration with deterministic rule-based fallback for file explanations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import requests

from graph_builder import DependencyGraphData
from risk_analyzer import FileRiskReport
from scanner import FileAnalysis, ScanResult

DEFAULT_OLLAMA_URL = "http://localhost:11434"


@dataclass
class OllamaStatus:
    """Availability status and discovered local models from Ollama."""

    available: bool
    models: List[str]
    message: str


@dataclass
class FileExplanation:
    """Structured explanation for a single repository file."""

    path: str
    used_ai: bool
    model_name: str
    status_note: str
    what_it_does: str
    why_it_exists: str
    key_symbols: str
    inputs_outputs: str
    relationships: str
    full_markdown: str


def check_ollama_status(base_url: str = DEFAULT_OLLAMA_URL) -> OllamaStatus:
    """Probe the local Ollama HTTP API for running status and installed models."""
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=2.0)
        if resp.status_code != 200:
            return OllamaStatus(
                available=False,
                models=[],
                message=f"Ollama responded with HTTP {resp.status_code}. Running in rule-based mode.",
            )
        payload = resp.json()
        models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
        if not models:
            return OllamaStatus(
                available=False,
                models=[],
                message="Ollama is running, but no local model is pulled (e.g. `ollama pull llama3.2`). Running in rule-based mode.",
            )
        return OllamaStatus(
            available=True,
            models=models,
            message=f"Ollama connected ({len(models)} local model(s) available).",
        )
    except requests.RequestException:
        return OllamaStatus(
            available=False,
            models=[],
            message="Ollama service not detected on localhost:11434. Running in rule-based mode.",
        )


def call_ollama_generate(
    prompt: str,
    model_name: str,
    base_url: str = DEFAULT_OLLAMA_URL,
    timeout: float = 45.0,
) -> str:
    """Send a prompt to the local Ollama /api/generate endpoint and return response text."""
    resp = requests.post(
        f"{base_url.rstrip('/')}/api/generate",
        json={
            "model": model_name,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.2,
            },
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return (data.get("response") or "").strip()


def _rule_based_explanation(
    record: FileAnalysis,
    dependents: List[str],
    risk: Optional[FileRiskReport],
) -> FileExplanation:
    """Build an accurate, beginner-friendly explanation purely from static AST and graph data."""
    if record.parse_error:
        what = (
            f"`{record.path}` is a {record.language} file that could not be fully parsed due to a syntax error: "
            f"{record.parse_error}."
        )
    elif not record.supported:
        what = (
            f"`{record.path}` is a {record.language} file ({record.line_count} lines). "
            f"{record.unsupported_reason or 'Static AST parsing is not active for this file type.'}"
        )
    elif record.module_docstring:
        what = record.module_docstring
    else:
        parts = []
        if record.classes:
            parts.append(f"defines {len(record.classes)} class(es) ({', '.join(c.name for c in record.classes[:4])})")
        if record.functions:
            parts.append(f"implements {len(record.functions)} function(s) ({', '.join(f.name for f in record.functions[:5])})")
        if parts:
            what = f"`{record.path}` is a {record.language} module that " + " and ".join(parts) + "."
        else:
            what = f"`{record.path}` is a {record.language} module with {record.line_count} lines of code."

    role_hint = risk.importance_role if risk else "repository component"
    if dependents and record.local_dependencies:
        why = (
            f"Acts as a {role_hint.lower()} connecting lower-level dependencies "
            f"({', '.join(record.local_dependencies[:3])}) to callers ({', '.join(dependents[:3])})."
        )
    elif dependents:
        why = (
            f"Provides shared functionality consumed directly by {len(dependents)} file(s): "
            f"{', '.join(dependents[:5])}."
        )
    elif record.local_dependencies:
        why = (
            f"Orchestrates or consumes {len(record.local_dependencies)} local module(s) "
            f"({', '.join(record.local_dependencies[:5])}) to implement higher-level behavior."
        )
    else:
        why = "Serves as a standalone or leaf file within the repository structure."

    symbol_lines = []
    for cls in record.classes[:6]:
        methods = ", ".join(cls.methods[:6]) if cls.methods else "no methods detected"
        doc = f" — {cls.docstring.splitlines()[0]}" if cls.docstring else ""
        symbol_lines.append(f"- Class `{cls.name}` (methods: {methods}){doc}")
    for fn in record.functions[:8]:
        sig = f"{fn.name}({', '.join(fn.args)})"
        doc = f" — {fn.docstring.splitlines()[0]}" if fn.docstring else ""
        symbol_lines.append(f"- Function `{sig}`{doc}")
    key_symbols = "\n".join(symbol_lines) if symbol_lines else "No top-level functions or classes detected."

    io_hints = []
    for fn in record.functions[:5]:
        in_str = ", ".join(fn.args) if fn.args else "no parameters"
        out_str = fn.returns if fn.returns else "unspecified return type"
        io_hints.append(f"- `{fn.name}`: takes ({in_str}) -> returns {out_str}")
    inputs_outputs = (
        "\n".join(io_hints)
        if io_hints
        else "No explicit function signatures with typed inputs/outputs were extracted."
    )

    rel_parts = []
    if record.local_dependencies:
        rel_parts.append(f"Imports local files: {', '.join(record.local_dependencies)}")
    else:
        rel_parts.append("Imports no local repository files.")
    if dependents:
        rel_parts.append(f"Imported by: {', '.join(dependents)}")
    else:
        rel_parts.append("No other repository files import this file.")
    if record.external_imports:
        rel_parts.append(f"External / stdlib imports: {', '.join(record.external_imports[:8])}")
    relationships = "\n".join(f"- {p}" for p in rel_parts)

    full_md = (
        f"**What it does**\n{what}\n\n"
        f"**Why it exists**\n{why}\n\n"
        f"**Important functions and classes**\n{key_symbols}\n\n"
        f"**Inputs and outputs**\n{inputs_outputs}\n\n"
        f"**Relationship with other files**\n{relationships}"
    )

    return FileExplanation(
        path=record.path,
        used_ai=False,
        model_name="Rule-based static analyzer",
        status_note="Ollama AI is unavailable; showing deterministic explanation from AST and dependency graph.",
        what_it_does=what,
        why_it_exists=why,
        key_symbols=key_symbols,
        inputs_outputs=inputs_outputs,
        relationships=relationships,
        full_markdown=full_md,
    )


def explain_file(
    file_path: str,
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_report: Optional[FileRiskReport] = None,
    model_name: Optional[str] = None,
    ollama_url: str = DEFAULT_OLLAMA_URL,
) -> FileExplanation:
    """
    Explain a file in plain English using a local Ollama LLM when available,
    falling back seamlessly to rule-based AST + graph analysis.
    """
    record = scan.files[file_path]
    dependents = (
        sorted(graph_data.graph.predecessors(file_path))
        if file_path in graph_data.graph
        else []
    )
    fallback = _rule_based_explanation(record, dependents, risk_report)

    if not model_name:
        return fallback

    fn_desc = [
        f"{'async ' if f.is_async else ''}def {f.name}({', '.join(f.args)})"
        + (f" -> {f.returns}" if f.returns else "")
        for f in record.functions[:15]
    ]
    cls_desc = [
        f"class {c.name}({', '.join(c.bases)}) methods=[{', '.join(c.methods[:8])}]"
        for c in record.classes[:10]
    ]

    prompt = f"""You are a senior software engineer explaining a source file to a beginner developer.
Be concise, accurate, and use simple plain English. Do NOT invent behavior not supported by the code below.

File path: {record.path}
Language: {record.language}
Lines: {record.line_count}
Imports local files: {', '.join(record.local_dependencies) or 'None'}
Imported by local files: {', '.join(dependents) or 'None'}
External/stdlib imports: {', '.join(record.external_imports) or 'None'}
Functions: {'; '.join(fn_desc) or 'None'}
Classes: {'; '.join(cls_desc) or 'None'}
Risk level: {risk_report.risk_level if risk_report else 'Unknown'}

Source code (secrets redacted):
```
{record.content_preview[:4000]}
```

Write a clear explanation with these exact five short markdown sections:
**What it does**
**Why it exists**
**Important functions and classes**
**Inputs and outputs**
**Relationship with other files**
"""

    try:
        ai_text = call_ollama_generate(prompt, model_name=model_name, base_url=ollama_url)
        if not ai_text:
            return fallback
        return FileExplanation(
            path=record.path,
            used_ai=True,
            model_name=model_name,
            status_note=f"Generated locally via Ollama ({model_name}).",
            what_it_does="",
            why_it_exists="",
            key_symbols="",
            inputs_outputs="",
            relationships="",
            full_markdown=ai_text,
        )
    except Exception:
        return fallback
