"""Change risk analyzer evaluating blast radius, depth, centrality, and structural role."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from graph_builder import DependencyGraphData, NodeMetrics
from scanner import ScanResult


@dataclass
class FileRiskReport:
    """Transparent change-risk evaluation for a single source file."""

    path: str
    risk_level: str  # "High", "Medium", or "Low"
    risk_score: float  # 0 to 100
    dependent_count: int
    transitive_dependents: int
    dependency_depth: int
    centrality: float
    pagerank: float
    importance_role: str
    reasons: List[str] = field(default_factory=list)
    summary: str = ""


def _determine_role(path: str, m: NodeMetrics, entry_points: List[str]) -> tuple[str, float]:
    """Identify the architectural role of a file and its normalized importance bonus (0-1)."""
    name_lower = path.split("/")[-1].lower()
    if path in entry_points:
        if m.in_degree > 0:
            return "Entry point & shared module", 0.9
        return "Application entry point", 0.75
    if m.in_degree >= 2 and m.out_degree == 0:
        return "Foundational leaf module", 0.85
    if m.in_degree >= 2 and m.out_degree > 0:
        return "Core middleware / bridge module", 0.95
    if m.in_degree == 1:
        return "Supporting module", 0.45
    if any(k in name_lower for k in ("config", "settings", "db", "database", "auth", "security")):
        return "Core configuration / domain file", 0.65
    return "Isolated or leaf consumer", 0.2


def _build_explanation(
    path: str,
    level: str,
    m: NodeMetrics,
    role: str,
    func_count: int,
    class_count: int,
) -> tuple[List[str], str]:
    """
    Generate clear, accurate reasons why a file received its risk level.
    Avoids claiming a file is dangerous merely for having many imports.
    """
    reasons: List[str] = []

    if m.transitive_dependents > 0:
        reasons.append(
            f"Blast radius: {m.in_degree} direct dependent(s) and {m.transitive_dependents} total downstream file(s) rely on its public symbols."
        )
    else:
        reasons.append(
            "Blast radius: No other scanned files import this module directly, so edits are locally contained."
        )

    if m.dependent_depth > 0 or m.import_depth > 0:
        reasons.append(
            f"Dependency depth: Sits beneath {m.dependent_depth} layer(s) of callers and reaches {m.import_depth} layer(s) of imports."
        )

    if m.betweenness > 0 or m.pagerank > 0:
        reasons.append(
            f"Graph centrality: Betweenness {m.betweenness:.3f}, PageRank {m.pagerank:.3f}, role classified as '{role}'."
        )

    if m.in_cycle:
        reasons.append(
            "Circular coupling: Participates in a circular import cycle, which can cause bidirectional ripple effects or import-order issues."
        )

    if m.out_degree >= 3 and m.in_degree == 0:
        reasons.append(
            f"Coordination note: Imports {m.out_degree} local modules as a high-level orchestrator; it is sensitive to upstream changes rather than risky to dependents."
        )

    if func_count + class_count >= 6:
        reasons.append(
            f"API surface: Defines {func_count} function(s) and {class_count} class(es), increasing contract surface area."
        )

    if level == "High":
        summary = (
            f"{path} is rated High risk because it acts as a {role.lower()} with "
            f"{m.transitive_dependents} downstream dependent(s) and elevated structural centrality. "
            f"Interface or behavior changes here can propagate across multiple modules and should be paired with regression checks."
        )
    elif level == "Medium":
        summary = (
            f"{path} is rated Medium risk. As a {role.lower()}, modifications affect "
            f"{m.transitive_dependents} downstream file(s) or rely on multi-layer upstream dependencies, "
            f"warranting targeted testing of connected callers."
        )
    else:
        summary = (
            f"{path} is rated Low risk because few or no other modules depend on it directly. "
            f"Changes remain largely localized to this file."
        )

    return reasons, summary


def analyze_risk(scan: ScanResult, graph_data: DependencyGraphData) -> Dict[str, FileRiskReport]:
    """Compute transparent risk scores and classifications for all graph nodes."""
    nodes = list(graph_data.metrics.values())
    if not nodes:
        return {}

    max_trans_dep = max((m.transitive_dependents for m in nodes), default=1) or 1
    max_depth = max((m.dependent_depth + m.import_depth for m in nodes), default=1) or 1
    max_pr = max((m.pagerank for m in nodes), default=1.0) or 1.0
    max_btw = max((m.betweenness for m in nodes), default=1.0) or 1.0

    reports: Dict[str, FileRiskReport] = {}

    for path, m in graph_data.metrics.items():
        file_rec = scan.files.get(path)
        func_count = len(file_rec.functions) if file_rec else 0
        class_count = len(file_rec.classes) if file_rec else 0

        role, role_importance = _determine_role(path, m, graph_data.entry_points)

        # Normalize weighted structural signals into [0, 100].
        dep_factor = m.transitive_dependents / max_trans_dep
        depth_factor = (m.dependent_depth + m.import_depth) / max_depth
        centrality_factor = 0.55 * (m.pagerank / max_pr) + 0.45 * (m.betweenness / max_btw)
        cycle_bonus = 0.12 if m.in_cycle else 0.0

        # Weight dependents and centrality higher than raw import count.
        raw_score = (
            0.40 * dep_factor
            + 0.25 * centrality_factor
            + 0.20 * role_importance
            + 0.15 * depth_factor
            + cycle_bonus
        ) * 100.0
        score = round(min(100.0, max(0.0, raw_score)), 1)

        # Classification balances relative score and real blast-radius impact.
        if score >= 62.0 or (m.transitive_dependents >= 3 and m.in_degree >= 2):
            level = "High"
        elif score >= 34.0 or m.transitive_dependents >= 1 or m.in_cycle:
            level = "Medium"
        else:
            level = "Low"

        reasons, summary = _build_explanation(path, level, m, role, func_count, class_count)

        reports[path] = FileRiskReport(
            path=path,
            risk_level=level,
            risk_score=score,
            dependent_count=m.in_degree,
            transitive_dependents=m.transitive_dependents,
            dependency_depth=m.dependent_depth + m.import_depth,
            centrality=round(max(m.betweenness, m.pagerank), 4),
            pagerank=m.pagerank,
            importance_role=role,
            reasons=reasons,
            summary=summary,
        )

    return reports
