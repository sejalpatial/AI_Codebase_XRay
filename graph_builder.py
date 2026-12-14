"""NetworkX dependency graph construction and structural metric calculation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Set

import networkx as nx

from scanner import FileAnalysis, ScanResult


@dataclass
class NodeMetrics:
    """Graph-derived structural metrics for a single file node."""

    path: str
    in_degree: int  # Direct dependents (files importing this file)
    out_degree: int  # Direct dependencies (files imported by this file)
    total_degree: int
    transitive_dependents: int  # Direct + indirect files relying on this file
    transitive_dependencies: int  # Direct + indirect files this file relies on
    dependent_depth: int  # Max hop depth of downstream dependents
    import_depth: int  # Max hop depth of upstream imports
    betweenness: float
    pagerank: float
    in_cycle: bool
    is_hub: bool


@dataclass
class DependencyGraphData:
    """Container holding the NetworkX DiGraph and precomputed structural metrics."""

    graph: nx.DiGraph  # Edge (u -> v) means file u depends on / imports file v
    metrics: Dict[str, NodeMetrics]
    cycles: List[List[str]] = field(default_factory=list)
    hub_files: List[str] = field(default_factory=list)
    entry_points: List[str] = field(default_factory=list)


def _bfs_max_distance(graph: nx.DiGraph, start: str) -> tuple[int, int]:
    """
    Cycle-safe BFS returning (reachable_node_count, max_shortest_path_depth)
    from `start` along directed edges.
    """
    visited: Dict[str, int] = {start: 0}
    queue: deque[str] = deque([start])
    max_depth = 0

    while queue:
        current = queue.popleft()
        cur_dist = visited[current]
        for neighbor in graph.successors(current):
            if neighbor not in visited:
                next_dist = cur_dist + 1
                visited[neighbor] = next_dist
                if next_dist > max_depth:
                    max_depth = next_dist
                queue.append(neighbor)

    return max(0, len(visited) - 1), max_depth


def _detect_entry_points(files: Dict[str, FileAnalysis], graph: nx.DiGraph) -> List[str]:
    """Identify likely application entry points (0 incoming imports, conventional names, or __main__)."""
    entry_names = {"main.py", "app.py", "run.py", "cli.py", "manage.py", "server.py", "index.py"}
    entries: List[str] = []

    for path, record in files.items():
        if not record.supported:
            continue
        name_lower = record.name.lower()
        has_main_guard = "__name__" in record.content_preview and "__main__" in record.content_preview
        in_deg = graph.in_degree(path) if path in graph else 0
        out_deg = graph.out_degree(path) if path in graph else 0

        if name_lower in entry_names or has_main_guard or (in_deg == 0 and out_deg > 0):
            entries.append(path)

    return sorted(entries)


def build_dependency_graph(scan: ScanResult) -> DependencyGraphData:
    """
    Build a directed dependency graph from ScanResult where edge A -> B means
    file A imports/depends on local file B.
    """
    graph = nx.DiGraph()

    # Add nodes for all supported source files (plus any unsupported files referenced as deps).
    for rel_path, record in scan.files.items():
        if record.supported or record.local_dependencies:
            graph.add_node(
                rel_path,
                language=record.language,
                functions=len(record.functions),
                classes=len(record.classes),
                size_bytes=record.size_bytes,
                line_count=record.line_count,
                parse_error=record.parse_error or "",
            )

    for rel_path, record in scan.files.items():
        for target in record.local_dependencies:
            if target in scan.files and target != rel_path:
                if target not in graph:
                    t_rec = scan.files[target]
                    graph.add_node(
                        target,
                        language=t_rec.language,
                        functions=len(t_rec.functions),
                        classes=len(t_rec.classes),
                        size_bytes=t_rec.size_bytes,
                        line_count=t_rec.line_count,
                        parse_error=t_rec.parse_error or "",
                    )
                graph.add_edge(rel_path, target)

    # Detect circular dependencies safely (cap enumeration for very large cyclic graphs).
    cycles: List[List[str]] = []
    cycle_nodes: Set[str] = set()
    try:
        for idx, cycle in enumerate(nx.simple_cycles(graph)):
            if idx >= 25:
                break
            cycles.append(cycle)
            cycle_nodes.update(cycle)
    except Exception:
        cycles = []

    if graph.number_of_nodes() > 0:
        betweenness = nx.betweenness_centrality(graph, normalized=True)
        try:
            pagerank = nx.pagerank(graph, alpha=0.85)
        except Exception:
            n = graph.number_of_nodes()
            pagerank = {node: 1.0 / n for node in graph.nodes()}
    else:
        betweenness = {}
        pagerank = {}

    reversed_graph = graph.reverse(copy=False)

    # Determine hub threshold dynamically so small and large repos both highlight true hubs.
    degrees = [graph.degree(n) for n in graph.nodes()]
    avg_degree = (sum(degrees) / len(degrees)) if degrees else 0.0
    hub_threshold = max(2, int(round(avg_degree * 1.35)))

    metrics: Dict[str, NodeMetrics] = {}
    hub_files: List[str] = []

    for node in sorted(graph.nodes()):
        in_deg = graph.in_degree(node)
        out_deg = graph.out_degree(node)
        total_deg = in_deg + out_deg
        trans_dependents, dep_depth = _bfs_max_distance(reversed_graph, node)
        trans_dependencies, imp_depth = _bfs_max_distance(graph, node)
        is_hub = total_deg >= hub_threshold and total_deg > 0

        if is_hub:
            hub_files.append(node)

        metrics[node] = NodeMetrics(
            path=node,
            in_degree=in_deg,
            out_degree=out_deg,
            total_degree=total_deg,
            transitive_dependents=trans_dependents,
            transitive_dependencies=trans_dependencies,
            dependent_depth=dep_depth,
            import_depth=imp_depth,
            betweenness=round(betweenness.get(node, 0.0), 4),
            pagerank=round(pagerank.get(node, 0.0), 4),
            in_cycle=node in cycle_nodes,
            is_hub=is_hub,
        )

    hub_files.sort(key=lambda p: (-metrics[p].in_degree, -metrics[p].total_degree, p))
    entry_points = _detect_entry_points(scan.files, graph)

    return DependencyGraphData(
        graph=graph,
        metrics=metrics,
        cycles=cycles,
        hub_files=hub_files,
        entry_points=entry_points,
    )
