"""Change impact simulator showing direct, indirect, and path-level ripple effects."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List

import networkx as nx

from graph_builder import DependencyGraphData
from scanner import ScanResult


@dataclass
class ImpactReport:
    """Simulation output describing what breaks or needs review if target_file changes."""

    target_file: str
    directly_affected: List[str] = field(default_factory=list)
    indirectly_affected: List[str] = field(default_factory=list)
    hop_distances: Dict[str, int] = field(default_factory=dict)
    dependency_paths: List[List[str]] = field(default_factory=list)
    upstream_dependencies: List[str] = field(default_factory=list)
    explanation: str = ""


def simulate_change_impact(
    target_file: str,
    scan: ScanResult,
    graph_data: DependencyGraphData,
    max_paths: int = 25,
) -> ImpactReport:
    """
    Simulate modifying `target_file` by walking reverse dependency edges:
    if A imports B, modifying B directly affects A.
    """
    graph = graph_data.graph
    if target_file not in graph:
        return ImpactReport(
            target_file=target_file,
            explanation=f"'{target_file}' has no parsed local dependency edges in the graph.",
        )

    direct = sorted(graph.predecessors(target_file))
    upstream = sorted(graph.successors(target_file))

    # BFS along reversed edges to find shortest hop distance to every affected file.
    rev_graph = graph.reverse(copy=False)
    distances: Dict[str, int] = {target_file: 0}
    queue: deque[str] = deque([target_file])

    while queue:
        current = queue.popleft()
        for caller in sorted(rev_graph.successors(current)):
            if caller not in distances:
                distances[caller] = distances[current] + 1
                queue.append(caller)

    distances.pop(target_file, None)
    indirect = sorted(
        [f for f, d in distances.items() if d > 1],
        key=lambda f: (distances[f], f),
    )

    # Collect readable simple dependency chains from affected files down to target_file.
    paths: List[List[str]] = []
    ordered_affected = direct + indirect
    for affected in ordered_affected:
        if len(paths) >= max_paths:
            break
        try:
            for p in nx.all_simple_paths(graph, source=affected, target=target_file, cutoff=6):
                paths.append(p)
                if len(paths) >= max_paths:
                    break
        except nx.NetworkXNoPath:
            continue

    total_affected = len(direct) + len(indirect)
    target_record = scan.files.get(target_file)
    exported_symbols = []
    if target_record:
        exported_symbols.extend([f.name for f in target_record.functions[:5]])
        exported_symbols.extend([c.name for c in target_record.classes[:5]])

    symbol_note = (
        f" Key symbols defined here include {', '.join(exported_symbols)}."
        if exported_symbols
        else ""
    )

    if total_affected == 0:
        explanation = (
            f"No other repository files import `{target_file}`.{symbol_note} "
            "Changes here carry a minimal ripple effect unless external scripts or entry points invoke it dynamically."
        )
    else:
        explanation = (
            f"Modifying `{target_file}` directly affects {len(direct)} file(s) "
            f"and indirectly reaches {len(indirect)} additional file(s) ({total_affected} total).{symbol_note} "
            "Verify function signatures, return types, and shared data contracts along the dependency paths below."
        )

    return ImpactReport(
        target_file=target_file,
        directly_affected=direct,
        indirectly_affected=indirect,
        hop_distances=distances,
        dependency_paths=paths,
        upstream_dependencies=upstream,
        explanation=explanation,
    )
