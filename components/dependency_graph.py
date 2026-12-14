"""Interactive Pyvis dependency graph with dark-charcoal monochrome styling and node inspection."""

from __future__ import annotations

import json
from typing import Dict

import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from graph_builder import DependencyGraphData
from risk_analyzer import FileRiskReport
from scanner import ScanResult


def _build_pyvis_html(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
) -> str:
    """
    Generate a self-contained dark-monochrome Pyvis HTML graph enhanced with:
    - Live node search & zoom-to-node
    - Zoom in / out / fit / reset controls
    - Click-to-inspect details panel
    - Incoming (solid bright white) vs outgoing (dashed grey) dependency highlighting
    - Visual distinction for highly connected hub files
    """
    net = Network(
        height="540px",
        width="100%",
        directed=True,
        bgcolor="#0F0F12",
        font_color="#F4F4F5",
        cdn_resources="in_line",
    )

    net.set_options(
        json.dumps(
            {
                "nodes": {
                    "shape": "box",
                    "margin": 10,
                    "font": {
                        "face": "JetBrains Mono, Consolas, monospace",
                        "size": 12,
                    },
                    "borderWidth": 1.2,
                },
                "edges": {
                    "arrows": {"to": {"enabled": True, "scaleFactor": 0.65}},
                    "smooth": {"type": "cubicBezier", "roundness": 0.25},
                    "width": 1.2,
                },
                "physics": {
                    "enabled": True,
                    "barnesHut": {
                        "gravitationalConstant": -3200,
                        "centralGravity": 0.25,
                        "springLength": 155,
                        "springConstant": 0.04,
                        "damping": 0.15,
                    },
                    "stabilization": {"iterations": 180},
                },
                "interaction": {
                    "hover": True,
                    "navigationButtons": False,
                    "keyboard": True,
                },
            }
        )
    )

    node_details: Dict[str, dict] = {}
    graph = graph_data.graph

    for path in sorted(graph.nodes()):
        rec = scan.files.get(path)
        m = graph_data.metrics[path]
        risk = risk_reports.get(path)
        is_hub = m.is_hub
        is_entry = path in graph_data.entry_points

        if is_hub:
            bg = "#F4F4F5"
            fg = "#0C0C0E"
            border = "#FFFFFF"
            border_w = 2.4
        elif is_entry:
            bg = "#3F3F46"
            fg = "#FAFAFA"
            border = "#A1A1AA"
            border_w = 1.8
        else:
            bg = "#18181B"
            fg = "#E4E4E7"
            border = "#52525B"
            border_w = 1.2

        short_label = path if len(path) <= 28 else "..." + path[-25:]
        if is_hub:
            short_label = f"{short_label}  [{m.total_degree}]"

        net.add_node(
            path,
            label=short_label,
            title=f"{path} (in: {m.in_degree}, out: {m.out_degree})",
            color={
                "background": bg,
                "border": border,
                "highlight": {"background": "#FFFFFF", "border": "#FFFFFF"},
                "hover": {"background": "#27272A", "border": "#F4F4F5"},
            },
            font={"color": fg, "size": 13 if is_hub else 12},
            borderWidth=border_w,
        )

        incoming = sorted(graph.predecessors(path))
        outgoing = sorted(graph.successors(path))
        node_details[path] = {
            "path": path,
            "language": rec.language if rec else "Unknown",
            "lines": rec.line_count if rec else 0,
            "functions": [f.name for f in rec.functions[:12]] if rec else [],
            "classes": [c.name for c in rec.classes[:10]] if rec else [],
            "incoming": incoming,
            "outgoing": outgoing,
            "is_hub": is_hub,
            "is_entry": is_entry,
            "risk_level": risk.risk_level if risk else "Low",
            "risk_score": risk.risk_score if risk else 0.0,
            "role": risk.importance_role if risk else "Module",
            "base_bg": bg,
            "base_fg": fg,
            "base_border": border,
        }

    for src, dst in sorted(graph.edges()):
        net.add_edge(
            src,
            dst,
            color={"color": "#52525B", "highlight": "#F4F4F5", "hover": "#A1A1AA"},
        )

    raw_html = net.generate_html()
    details_json = json.dumps(node_details)

    custom_style = """
    <style>
      * { box-sizing: border-box; }
      body {
        margin: 0;
        padding: 0;
        background: #0C0C0E;
        color: #F4F4F5;
        font-family: Inter, -apple-system, BlinkMacSystemFont, sans-serif;
      }
      .xray-graph-toolbar {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 10px 0 12px 0;
        border-bottom: 1px solid #27272A;
        margin-bottom: 8px;
      }
      .xray-search-wrap {
        display: flex;
        align-items: center;
        gap: 8px;
        flex: 1;
        min-width: 220px;
      }
      .xray-search-input {
        width: 100%;
        max-width: 340px;
        padding: 7px 10px;
        border: 1px solid #27272A;
        border-radius: 3px;
        font-size: 13px;
        color: #F4F4F5;
        background: #141417;
        outline: none;
        font-family: JetBrains Mono, monospace;
      }
      .xray-search-input:focus { border-color: #F4F4F5; }
      .xray-btn-row {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }
      .xray-btn {
        background: #141417;
        color: #F4F4F5;
        border: 1px solid #27272A;
        border-radius: 3px;
        padding: 6px 11px;
        font-size: 12px;
        cursor: pointer;
        font-weight: 500;
      }
      .xray-btn:hover { background: #1F1F24; border-color: #71717A; }
      .xray-legend {
        display: flex;
        gap: 16px;
        flex-wrap: wrap;
        font-size: 11px;
        color: #A1A1AA;
        padding: 6px 0 10px 0;
      }
      .xray-dot {
        display: inline-block;
        width: 9px;
        height: 9px;
        margin-right: 5px;
        vertical-align: middle;
        border: 1px solid #71717A;
      }
      .xray-inspector {
        margin-top: 10px;
        padding-top: 14px;
        border-top: 1px solid #27272A;
        font-size: 13px;
        line-height: 1.55;
      }
      .xray-ins-head {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        flex-wrap: wrap;
        gap: 8px;
        margin-bottom: 8px;
      }
      .xray-ins-path {
        font-family: JetBrains Mono, monospace;
        font-size: 14px;
        font-weight: 600;
        color: #F4F4F5;
      }
      .xray-ins-meta {
        font-size: 12px;
        color: #A1A1AA;
      }
      .xray-ins-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
        gap: 16px;
        margin-top: 8px;
      }
      .xray-ins-label {
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #8E8E93;
        margin-bottom: 4px;
      }
      .xray-ins-list {
        font-family: JetBrains Mono, monospace;
        font-size: 12px;
        color: #E4E4E7;
        word-break: break-word;
      }
      #mynetwork {
        border: 1px solid #27272A !important;
        border-radius: 2px;
        background: #0F0F12;
      }
      .card, .card-body {
        border: none !important;
        box-shadow: none !important;
        padding: 0 !important;
        background: transparent !important;
      }
    </style>
    """

    toolbar_html = """
    <div class="xray-graph-toolbar">
      <div class="xray-search-wrap">
        <input id="xray-node-search" class="xray-search-input" type="text" placeholder="Search file node (e.g. auth.py)..." list="xray-node-list" />
        <datalist id="xray-node-list"></datalist>
        <button class="xray-btn" onclick="xrayFocusSearch()">Focus</button>
      </div>
      <div class="xray-btn-row">
        <button class="xray-btn" onclick="xrayZoom(1.25)">Zoom +</button>
        <button class="xray-btn" onclick="xrayZoom(0.8)">Zoom -</button>
        <button class="xray-btn" onclick="xrayFit()">Fit</button>
        <button class="xray-btn" onclick="xrayResetHighlight()">Reset</button>
      </div>
    </div>
    <div class="xray-legend">
      <span><span class="xray-dot" style="background:#F4F4F5;"></span>Hub file (highly connected)</span>
      <span><span class="xray-dot" style="background:#3F3F46;"></span>Entry point</span>
      <span><span class="xray-dot" style="background:#18181B;"></span>Standard module</span>
      <span><strong style="color:#F4F4F5;">Solid white edge</strong> = incoming dependent (imports selected)</span>
      <span><strong style="color:#D4D4D8;">Dashed grey edge</strong> = outgoing dependency (imported by selected)</span>
    </div>
    """

    inspector_html = """
    <div id="xray-inspector" class="xray-inspector">
      <span style="color:#8E8E93;">Click any node in the graph or search above to inspect incoming/outgoing dependencies and symbols.</span>
    </div>
    <script>
      const XRAY_DETAILS = __DETAILS_JSON__;
      const datalist = document.getElementById("xray-node-list");
      Object.keys(XRAY_DETAILS).forEach(function(k) {
        const opt = document.createElement("option");
        opt.value = k;
        datalist.appendChild(opt);
      });

      function xrayZoom(factor) {
        if (typeof network === "undefined") return;
        const scale = network.getScale() * factor;
        network.moveTo({ scale: Math.max(0.2, Math.min(3.0, scale)), animation: { duration: 180 } });
      }

      function xrayFit() {
        if (typeof network === "undefined") return;
        network.fit({ animation: { duration: 250 } });
      }

      function xrayResetHighlight() {
        if (typeof nodes === "undefined" || typeof edges === "undefined") return;
        const nodeUpdates = [];
        nodes.get().forEach(function(n) {
          const meta = XRAY_DETAILS[n.id];
          if (!meta) return;
          nodeUpdates.push({
            id: n.id,
            color: { background: meta.base_bg, border: meta.base_border },
            font: { color: meta.base_fg }
          });
        });
        nodes.update(nodeUpdates);

        const edgeUpdates = [];
        edges.get().forEach(function(e) {
          edgeUpdates.push({
            id: e.id,
            color: { color: "#52525B" },
            width: 1.2,
            dashes: false
          });
        });
        edges.update(edgeUpdates);

        document.getElementById("xray-inspector").innerHTML =
          '<span style="color:#8E8E93;">Click any node in the graph or search above to inspect incoming/outgoing dependencies and symbols.</span>';
      }

      function xraySelectNode(nodeId) {
        const meta = XRAY_DETAILS[nodeId];
        if (!meta || typeof nodes === "undefined" || typeof edges === "undefined") return;

        const incomingSet = new Set(meta.incoming);
        const outgoingSet = new Set(meta.outgoing);

        const nodeUpdates = [];
        nodes.get().forEach(function(n) {
          if (n.id === nodeId) {
            nodeUpdates.push({
              id: n.id,
              color: { background: "#FFFFFF", border: "#FFFFFF" },
              font: { color: "#0C0C0E" }
            });
          } else if (incomingSet.has(n.id)) {
            nodeUpdates.push({
              id: n.id,
              color: { background: "#D4D4D8", border: "#FFFFFF" },
              font: { color: "#0C0C0E" }
            });
          } else if (outgoingSet.has(n.id)) {
            nodeUpdates.push({
              id: n.id,
              color: { background: "#27272A", border: "#A1A1AA" },
              font: { color: "#F4F4F5" }
            });
          } else {
            nodeUpdates.push({
              id: n.id,
              color: { background: "#121215", border: "#27272A" },
              font: { color: "#52525B" }
            });
          }
        });
        nodes.update(nodeUpdates);

        const edgeUpdates = [];
        edges.get().forEach(function(e) {
          if (e.to === nodeId) {
            edgeUpdates.push({
              id: e.id,
              color: { color: "#FAFAFA" },
              width: 2.6,
              dashes: false
            });
          } else if (e.from === nodeId) {
            edgeUpdates.push({
              id: e.id,
              color: { color: "#A1A1AA" },
              width: 2.0,
              dashes: [6, 4]
            });
          } else {
            edgeUpdates.push({
              id: e.id,
              color: { color: "#1F1F23" },
              width: 0.8,
              dashes: false
            });
          }
        });
        edges.update(edgeUpdates);

        const fmtList = function(arr, emptyText) {
          return arr && arr.length ? arr.join(", ") : emptyText;
        };

        document.getElementById("xray-inspector").innerHTML = `
          <div class="xray-ins-head">
            <span class="xray-ins-path">${meta.path}</span>
            <span class="xray-ins-meta">${meta.language} · ${meta.lines} lines · ${meta.role} · Risk: ${meta.risk_level} (${meta.risk_score})</span>
          </div>
          <div class="xray-ins-grid">
            <div>
              <div class="xray-ins-label">Incoming Dependents (${meta.incoming.length})</div>
              <div class="xray-ins-list">${fmtList(meta.incoming, "None")}</div>
            </div>
            <div>
              <div class="xray-ins-label">Outgoing Dependencies (${meta.outgoing.length})</div>
              <div class="xray-ins-list">${fmtList(meta.outgoing, "None")}</div>
            </div>
            <div>
              <div class="xray-ins-label">Functions (${meta.functions.length})</div>
              <div class="xray-ins-list">${fmtList(meta.functions, "None")}</div>
            </div>
            <div>
              <div class="xray-ins-label">Classes (${meta.classes.length})</div>
              <div class="xray-ins-list">${fmtList(meta.classes, "None")}</div>
            </div>
          </div>
        `;
      }

      function xrayFocusSearch() {
        const query = document.getElementById("xray-node-search").value.trim().toLowerCase();
        if (!query) {
          xrayResetHighlight();
          return;
        }
        const match = Object.keys(XRAY_DETAILS).find(function(k) {
          return k.toLowerCase() === query || k.toLowerCase().includes(query);
        });
        if (match && typeof network !== "undefined") {
          xraySelectNode(match);
          network.focus(match, { scale: 1.25, animation: { duration: 300 } });
        }
      }

      document.getElementById("xray-node-search").addEventListener("keydown", function(ev) {
        if (ev.key === "Enter") {
          xrayFocusSearch();
        }
      });

      if (typeof network !== "undefined") {
        network.on("click", function(params) {
          if (params.nodes && params.nodes.length > 0) {
            xraySelectNode(params.nodes[0]);
          } else {
            xrayResetHighlight();
          }
        });
      }
    </script>
    """.replace("__DETAILS_JSON__", details_json)

    patched = raw_html.replace("</head>", f"{custom_style}</head>")
    patched = patched.replace('<div id="mynetwork"', f'{toolbar_html}<div id="mynetwork"')
    patched = patched.replace("</body>", f"{inspector_html}</body>")
    return patched


def render_dependency_graph(
    scan: ScanResult,
    graph_data: DependencyGraphData,
    risk_reports: Dict[str, FileRiskReport],
) -> None:
    """Render the interactive dependency graph section directly on the page."""
    st.markdown(
        '<div class="xray-section-label">02 / INTERACTIVE DEPENDENCY GRAPH</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="xray-feature-guide">'
        'Visualizes how source files import each other. Arrows point from the importing file to the imported file. '
        'Click any file node (or search by name) to highlight its incoming callers (solid white) and outgoing imports (dashed grey), '
        'drag to pan, scroll or use Zoom +/- to inspect, and spot highly connected hub modules marked with [degree].'
        '</div>',
        unsafe_allow_html=True,
    )

    if graph_data.graph.number_of_nodes() == 0:
        st.info("No supported source files with dependency graph nodes were detected in this repository.")
        return

    st.caption(
        f"Showing {graph_data.graph.number_of_nodes()} module node(s) and "
        f"{graph_data.graph.number_of_edges()} directed dependency edge(s)."
    )

    html = _build_pyvis_html(scan, graph_data, risk_reports)
    components.html(html, height=790, scrolling=True)

    if graph_data.cycles:
        st.markdown('<hr class="xray-divider-subtle">', unsafe_allow_html=True)
        st.markdown('<div class="xray-subsection-title">Circular Dependencies Detected</div>', unsafe_allow_html=True)
        for cycle in graph_data.cycles[:8]:
            chain = " -> ".join([*cycle, cycle[0]])
            st.markdown(f"- `{chain}`")
