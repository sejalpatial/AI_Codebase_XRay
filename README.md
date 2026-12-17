# AI Codebase X-Ray

**AI Codebase X-Ray** is a local-first static code analysis and dependency intelligence web application built with Python and Streamlit. Upload a ZIP archive or point it at a public GitHub repository to inspect its architecture, explore an interactive dependency graph, evaluate change risk, simulate modification impact, and ask questions about the codebase.
[AI Codebase X-Ray](https://modnlx56zzatc23cdmhw2a.streamlit.app/)

---

## Features

- **Repository Loader (Safe & Read-Only):** Upload a `.zip` archive, clone a public `https://github.com/<owner>/<repo>` URL shallowly, or explore the bundled `sample_project`. Uploaded source code is **never executed**.
- **AST & Multi-Language Scanner:** Uses Python's `ast` module to extract functions, classes, docstrings, and local vs. standard-library/third-party imports across nested packages while handling syntax errors gracefully. Includes optional Tree-sitter parsing for JavaScript and clearly flags unsupported file types.
- **Interactive Dependency Graph:** Powered by NetworkX and Pyvis in a clean monochrome interface. Click any node to highlight incoming dependents (solid lines) and outgoing dependencies (dashed lines), inspect symbols, spot highly connected hub modules, zoom/pan, and search files.
- **Searchable File Explorer & AI Explanation:** Browse files in a filterable tree, inspect incoming/outgoing dependencies and AST symbols, and read plain-English explanations via local **Ollama** (with automatic deterministic rule-based fallback when Ollama is unavailable).
- **Change Risk Analyzer:** Evaluates each file using dependent count, dependency depth, graph centrality (PageRank and betweenness), circular coupling, and architectural role—providing clear Low/Medium/High explanations.
- **Impact Simulator:** Select any file to see directly affected files (1 hop), indirectly affected files (2+ hops), and exact dependency chains.
- **Ask Your Repository:** Retrieval-based Q&A using TF-IDF + AST/graph boosting to select only relevant files for context before querying Ollama (or synthesizing grounded evidence in rule-based mode).

---

## Project Structure

```text
AI_Codebase_XRay/
├── app.py                   # Streamlit entry point & monochrome UI layout
├── repository_loader.py     # ZIP extraction, shallow GitHub clone, sample loader
├── scanner.py               # Python AST & optional Tree-sitter static scanner
├── graph_builder.py         # NetworkX DiGraph, centrality, hubs, cycle detection
├── risk_analyzer.py         # Multi-factor change risk scoring & explanations
├── impact_analyzer.py       # Direct/indirect blast radius & dependency paths
├── ai_explainer.py          # Ollama integration + rule-based file explanations
├── chatbot.py               # Retrieval-augmented repository Q&A engine
├── requirements.txt         # Python dependencies
├── .streamlit/config.toml   # Light monochrome Streamlit theme
├── components/
│   ├── dashboard.py         # Repository overview & structure charts
│   ├── dependency_graph.py  # Interactive Pyvis network visualization
│   ├── file_explorer.py     # Searchable tree + symbol inspector + AI view
│   ├── risk_view.py         # Change risk distribution & breakdown
│   ├── impact_view.py       # Impact simulation view
│   └── chat_interface.py    # Repository Q&A UI
├── utils/
│   ├── helpers.py           # File tree builder & safe text decoding
│   └── security.py          # GitHub URL validation, Zip-Slip guard, secret redaction
├── sample_project/          # Demonstration Python repository
│   ├── main.py
│   ├── auth.py
│   ├── database.py
│   ├── utils.py
│   └── services/
│       ├── __init__.py
│       └── report_service.py
└── tests/
    └── test_xray.py         # Automated verification suite
```

---

## Installation & Running

### 1. Create and activate a virtual environment

```powershell
cd AI_Codebase_XRay
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. (Optional) Enable Local AI Explanations with Ollama

AI Codebase X-Ray runs fully out of the box in **Rule-Based Static Analysis** mode. To enable local LLM explanations and natural-language Q&A without any paid API keys:

1. Install [Ollama](https://ollama.com/) and pull an open-weight model:
   ```powershell
   ollama pull llama3.2
   ```
2. Ensure Ollama is running (`ollama serve`). The app automatically detects running local models on `http://localhost:11434`.

### 4. Start the Web Application

```powershell
streamlit run app.py
```

Open the local URL printed in the terminal (typically `http://localhost:8501`).

### 5. Run the Automated Tests

```powershell
pytest tests/test_xray.py -v
```

---

## Security Practices

- **Zero code execution:** Files are parsed statically (`ast.parse`) and never imported or executed.
- **ZIP protections:** Guards against path traversal (`..` / absolute paths / symlinks), enforces a 25 MB upload limit, 60 MB extraction limit, and 1,000-file cap.
- **Ignored & sensitive paths:** Skips `.git`, `.venv`, `node_modules`, `__pycache__`, `.env*`, and private key/credential files.
- **Secret redaction:** Redacts common API key/password patterns before rendering code previews or sending snippets to a local LLM.
- **Strict GitHub URL checks:** Only accepts public `https://github.com/<owner>/<repo>` URLs and clones with hooks disabled (`--depth 1`).
