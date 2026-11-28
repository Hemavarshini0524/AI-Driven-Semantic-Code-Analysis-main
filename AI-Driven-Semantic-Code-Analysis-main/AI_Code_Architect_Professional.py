import streamlit as st

from pathlib import Path

import zipfile

import ast

import re

import textwrap

from io import BytesIO

import matplotlib.pyplot as plt

import networkx as nx

from analyzer.code_analyzer import analyze_code

from analyzer.ai_explainer import explain_code

from analyzer.java_analyzer import analyze_java_code

from analyzer.java_explainer import explain_java_code

from analyzer.diagram_generator import generate_diagram

from analyzer.project_analyzer import analyze_project

def create_project_architecture_diagram(project_files, dependencies):
    """Draw a centered file-level dependency diagram with readable file labels."""
    graph = nx.DiGraph()
    for filename in project_files:
        graph.add_node(str(filename))
    for dependency in dependencies:
        if not isinstance(dependency, dict):
            continue
        source_file = dependency.get("source")
        target_file = dependency.get("target")
        relationship = dependency.get("relationship", "depends on")
        if source_file and target_file:
            graph.add_edge(str(source_file), str(target_file), label=str(relationship))

    count = len(graph.nodes)
    # A larger canvas and a stable circular layout prevent outer nodes from
    # being pushed beyond the image bounds when filenames are long.
    fig_width = max(11, min(20, 5.0 + count * 1.25))
    fig_height = max(7, min(15, 5.5 + count * 0.75))
    fig, ax = plt.subplots(figsize=(fig_width, fig_height), facecolor="white")
    try:
        if count == 0:
            ax.text(0.5, 0.5, "No source files to display", ha="center", va="center")
        else:
            nodes = list(graph.nodes)
            if count == 1:
                positions = {nodes[0]: (0.5, 0.5)}
            else:
                positions = nx.circular_layout(graph, scale=1.0)

            # Keep each node label compact and wrap long paths at natural breaks.
            labels = {}
            for node in nodes:
                path = str(node).replace("\\", "/")
                parts = path.split("/")
                if len(parts) > 2:
                    path = "/".join(parts[:-1]) + "/\n" + parts[-1]
                labels[node] = textwrap.fill(path, width=25, break_long_words=True,
                                             break_on_hyphens=True)

            # Draw arrows first, then white-backed labels above them.
            nx.draw_networkx_edges(
                graph, positions, ax=ax, arrows=True, arrowstyle="-|>",
                arrowsize=20, edge_color="#71819a", width=1.8,
                connectionstyle="arc3,rad=0.12", min_source_margin=20,
                min_target_margin=20
            )
            for node, (x, y) in positions.items():
                ax.text(
                    x, y, labels[node], ha="center", va="center",
                    fontsize=8.5, fontweight="bold", color="#20314f",
                    multialignment="center",
                    bbox=dict(boxstyle="round,pad=0.75", facecolor="#e8efff",
                              edgecolor="#4264b5", linewidth=1.8)
                )
            if graph.number_of_edges():
                nx.draw_networkx_edge_labels(
                    graph, positions, edge_labels=nx.get_edge_attributes(graph, "label"),
                    ax=ax, font_size=7.5, font_color="#43536b", rotate=False,
                    label_pos=0.5,
                    bbox=dict(alpha=0.92, color="white", pad=2, linewidth=0)
                )
            else:
                ax.text(0.5, 0.04, "No cross-file dependency edges were detected.",
                        transform=ax.transAxes, ha="center", fontsize=10,
                        color="#64748b")

        ax.set_title("Project File Dependency Architecture", fontsize=16,
                     fontweight="bold", color="#1d2d4a", pad=22)
        # Fixed padded bounds keep every node and its label inside the canvas.
        ax.set_xlim(-1.55, 1.55)
        ax.set_ylim(-1.45, 1.45)
        ax.set_aspect("equal", adjustable="box")
        ax.axis("off")
        fig.tight_layout(pad=2.0)
        image_buffer = BytesIO()
        fig.savefig(image_buffer, format="png", dpi=200, bbox_inches="tight",
                    pad_inches=0.45, facecolor=fig.get_facecolor())
        image_buffer.seek(0)
        return image_buffer.getvalue()
    finally:
        plt.close(fig)

def extract_project_classes(source_files):

    """Extract class names, attributes, methods and inheritance from Python/Java files."""

    records = []

    for filename, source in source_files.items():

        suffix = Path(filename).suffix.lower()

        if suffix == ".py":

            try:

                tree = ast.parse(source)

            except SyntaxError:

                continue

            for node in ast.walk(tree):

                if isinstance(node, ast.ClassDef):

                    methods = [

                        child.name for child in node.body

                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))

                    ]

                    attributes = sorted({

                        target.attr

                        for child in ast.walk(node)

                        if isinstance(child, (ast.Assign, ast.AnnAssign))

                        for target in (

                            child.targets if isinstance(child, ast.Assign)

                            else [child.target]

                        )

                        for target in (ast.walk(target) if isinstance(target, ast.Attribute) else [])

                        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)

                        and target.value.id == "self"

                    })

                    bases = [

                        base.id for base in node.bases if isinstance(base, ast.Name)

                    ] + [

                        base.attr for base in node.bases if isinstance(base, ast.Attribute)

                    ]

                    records.append({

                        "name": node.name, "file": filename,

                        "methods": methods[:8], "attributes": attributes[:8],

                        "bases": bases

                    })

        elif suffix == ".java":

            class_pattern = re.compile(

                r'\b(?:class|interface|enum)\s+([A-Za-z_$][\w$]*)'

                r'(?:\s+extends\s+([A-Za-z_$][\w$]*))?'

            )

            for match in class_pattern.finditer(source):

                name, base = match.groups()

                # Approximate member extraction within the class body.

                start = match.end()

                brace = source.find("{", start)

                body = ""

                if brace >= 0:

                    depth = 0

                    for i in range(brace, len(source)):

                        if source[i] == "{":

                            depth += 1

                        elif source[i] == "}":

                            depth -= 1

                            if depth == 0:

                                body = source[brace + 1:i]

                                break

                methods = re.findall(

                    r'\b(?:public|protected|private)?\s*(?:static\s+)?'

                    r'[\w<>\[\],.?]+\s+(\w+)\s*\([^;{}]*\)\s*\{',

                    body

                )

                records.append({

                    "name": name, "file": filename,

                    "methods": methods[:8], "attributes": [], "bases": [base] if base else []

                })

    return records

def create_combined_class_uml(source_files):

    """Render a compact class-level UML-style diagram from extracted source declarations."""

    classes = extract_project_classes(source_files)

    if not classes:

        return None, classes

    graph = nx.DiGraph()

    by_name = {item["name"]: item for item in classes}

    for item in classes:

        graph.add_node(item["name"])

        for base in item["bases"]:

            if base in by_name:

                graph.add_edge(item["name"], base, label="inherits")

    # Show likely associations where a class refers to another class in its file.

    for item in classes:

        source = source_files.get(item["file"], "")

        for other in classes:

            if other["name"] != item["name"] and other["name"] in source:

                if not graph.has_edge(item["name"], other["name"]):

                    graph.add_edge(item["name"], other["name"], label="uses")

    width = max(10, min(18, 3.2 * len(classes)))

    height = max(6, min(14, 2.2 * len(classes)))

    fig, ax = plt.subplots(figsize=(width, height))

    try:

        if len(classes) == 1:

            positions = {classes[0]["name"]: (0, 0)}

        else:

            positions = nx.spring_layout(graph, seed=17, k=2.0)

        nx.draw_networkx_edges(

            graph, positions, ax=ax, arrows=True, arrowstyle="-|>",

            arrowsize=18, edge_color="#53677F", width=1.5,

            connectionstyle="arc3,rad=0.08"

        )

        for item in classes:

            name = item["name"]

            attrs = "\n".join(f"- {x}" for x in item["attributes"]) or "- (not extracted)"

            methods = "\n".join(f"+ {x}()" for x in item["methods"]) or "+ (no methods found)"

            label = f"{name}\n{item['file']}\n{'─' * 22}\n{attrs}\n{'─' * 22}\n{methods}"

            x, y = positions[name]

            ax.text(

                x, y, label, ha="center", va="center", fontsize=7,

                bbox=dict(boxstyle="round,pad=0.6", facecolor="#E8F1FF",

                          edgecolor="#2457A7", linewidth=1.4)

            )

        if graph.number_of_edges():

            nx.draw_networkx_edge_labels(

                graph, positions, edge_labels=nx.get_edge_attributes(graph, "label"),

                ax=ax, font_size=8, rotate=False

            )

        ax.set_title("Combined Project Class Diagram (UML-style)", fontsize=14, fontweight="bold")

        ax.axis("off")

        fig.tight_layout()

        output = BytesIO()

        fig.savefig(output, format="png", dpi=180, bbox_inches="tight")

        output.seek(0)

        return output.getvalue(), classes

    finally:

        plt.close(fig)

def explain_combined_class_uml(classes):

    if not classes:

        return "No class declarations were extracted from the supported source files."

    lines = [

        f"Detected **{len(classes)} class/interface/enum declaration(s)** across the uploaded project.",

        "The diagram shows extracted class names, source files, selected attributes, methods and recognized inheritance."

    ]

    for item in classes:

        lines.append(

            f"- **{item['name']}** in \`{item['file']}\`: "

            f"{len(item['attributes'])} attribute(s), {len(item['methods'])} method(s)."

        )

        for base in item["bases"]:

            lines.append(f"  - Inherits from \`{base}\`.")

    lines.append(

        "\nThis is a static, UML-style approximation. Python attributes and Java members "

        "are extracted using syntax/structural patterns; dynamic relationships and some "

        "complex Java syntax may not be represented."

    )

    return "\n".join(lines)

def explain_project_architecture(project_files, dependencies, project_errors):

    """Explain the file-level architecture using the analyzer's reported results."""

    lines = [

        "### Project architecture overview",

        f"The ZIP contains **{len(project_files)} supported source file(s)**.",

        f"The analyzer detected **{len(dependencies)} cross-file relationship(s)**."

    ]

    if dependencies:

        lines.append("\n### What the relationships mean")

        for item in dependencies:

            if not isinstance(item, dict):

                continue

            source = item.get("source", "Unknown source")

            target = item.get("target", "Unknown target")

            relation = item.get("relationship", "depends on")

            lines.append(f"- \`{source}\` **{relation}** \`{target}\`.")

    else:

        lines.append(

            "\nNo cross-file relationships were detected. The files may be "

            "independent, or their relationships may not be recognized by the analyzer."

        )

    lines.append("\n### Files included")

    for filename in project_files:

        lines.append(f"- \`{filename}\`")

    lines.append("\n### Analysis notes")

    if project_errors:

        lines.append(

            f"The analyzer reported **{len(project_errors)} warning(s)**. "

            "Review the warnings in the analysis results."

        )

    else:

        lines.append("The analyzer reported no parsing warnings for this project.")

    lines.append(

        "\n**Diagram scope:** This is a file-level project architecture diagram. "

        "Its nodes represent source files and its arrows represent detected "

        "cross-file dependencies. It is not a class-level UML diagram."

    )

    return "\n".join(lines)

def explain_uml_diagram(classes, functions, relationships, imports):

    """Create a plain-language explanation from detected source-code elements."""

    sections = []

    sections.append("### 1. Architecture overview")

    if classes:

        class_names = ", ".join(str(name) for name in classes)

        sections.append(

            f"The analyzer detected {len(classes)} class(es): {class_names}."

        )

    else:

        sections.append(

            "No classes were detected. The diagram may therefore show "

            "functions or other source-code elements instead."

        )

    sections.append("\n### 2. Classes")

    if classes:

        for class_name in classes:

            sections.append(

                f"- **{class_name}** is a class identified in the uploaded source file. "

                "Its exact responsibility depends on the code inside the class."

            )

    else:

        sections.append("- No classes were detected.")

    sections.append("\n### 3. Methods and functions")

    if functions:

        sections.append(

            f"The analyzer detected {len(functions)} method(s) or function(s):"

        )

        for function_name in functions:

            sections.append(f"- \`{function_name}\`")

    else:

        sections.append("- No methods or functions were detected.")

    sections.append("\n### 4. Relationships")

    if relationships:

        for relationship in relationships:

            sections.append(f"- {relationship}")

        sections.append(

            "These are the relationships reported by the static analyzer."

        )

    else:

        sections.append(

            "The analyzer did not detect any explicit class relationships "

            "in this file. This does not necessarily mean that no relationships exist."

        )

    sections.append("\n### 5. Imported dependencies")

    if imports:

        for imported_module in imports:

            sections.append(f"- \`{imported_module}\`")

        sections.append(

            "Imports show which external or other code modules this file refers to."

        )

    else:

        sections.append("- No imports were detected.")

    sections.append("\n### 6. Overall interpretation")

    sections.append(

        "The UML-style diagram is a structural view of the elements detected "

        "in the uploaded source code. Use the class, method, relationship and "

        "dependency details above to understand how the detected parts fit together. "

        "This explanation is generated from static-analysis results; it is not "

        "a generative-AI interpretation."

    )

    return "\n".join(sections)

# ==================================================

# PAGE CONFIGURATION

# ==================================================

st.set_page_config(

    page_title="AI Code Architect",

    page_icon="🏗️",

    layout="wide"

)

# ==================================================
# PROFESSIONAL DASHBOARD DESIGN
# ==================================================

st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');
:root{--ink:#17243b;--muted:#68758a;--paper:#f5f7fb;--line:#e4e9f2;--blue:#4568d7;--violet:#7655c7;--navy:#111d33;}
html,body,[class*="css"]{font-family:'DM Sans',sans-serif;}
.stApp,[data-testid="stAppViewContainer"]{background:var(--paper);color:var(--ink);}
.block-container{max-width:1440px;padding:1.7rem 3rem 4rem;}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#111d33 0%,#182945 100%);border-right:1px solid #263854;}
[data-testid="stSidebar"]>div:first-child{padding:1.7rem 1.15rem;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] span,
[data-testid="stSidebar"] label{color:#dce5f4!important;}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3{color:#fff!important;}
[data-testid="stSidebar"] hr{border-color:#344560!important;}
[data-testid="stSidebar"] [role="radiogroup"] label{background:#1b2c48;border:1px solid #314563;border-radius:10px;padding:10px 12px;margin:5px 0;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked){background:#314b78;border-color:#7898e8;}
.dashboard-hero{position:relative;overflow:hidden;padding:34px 38px 30px;border-radius:22px;background:linear-gradient(118deg,#101d34 0%,#203b67 58%,#59468b 100%);color:white;margin:0 0 25px;box-shadow:0 16px 38px rgba(22,39,69,.16);}
.dashboard-hero:after{content:'';position:absolute;width:300px;height:300px;border:1px solid rgba(255,255,255,.12);border-radius:50%;right:-75px;top:-145px;box-shadow:0 0 0 35px rgba(255,255,255,.035),0 0 0 75px rgba(255,255,255,.025);}
.hero-eyebrow{font-size:.75rem;letter-spacing:2px;text-transform:uppercase;font-weight:700;color:#b9c9ed;margin-bottom:13px;}
.dashboard-hero h1{font-size:2.25rem!important;line-height:1.15;color:#fff!important;font-weight:800!important;margin:0 0 10px!important;letter-spacing:-1px;}
.dashboard-hero p{color:#e0e8f7!important;font-size:1rem;margin:0!important;max-width:700px;line-height:1.65;}
.hero-tags{display:flex;gap:9px;flex-wrap:wrap;margin-top:22px;}
.hero-tag{font-size:.76rem;font-weight:600;color:#f0f4ff;border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.09);border-radius:30px;padding:7px 12px;}
.section-intro{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;margin:28px 0 15px;}
.section-intro h2{font-size:1.45rem!important;color:var(--ink)!important;margin:0!important;font-weight:800!important;}
.section-intro p{color:var(--muted);margin:5px 0 0;font-size:.92rem;}
.panel-heading{font-size:1.05rem;font-weight:800;color:#1c2c47;margin:24px 0 8px;}
[data-testid="stFileUploader"]{background:#fff;border:1px solid #e1e7f1;border-radius:16px;padding:16px;box-shadow:0 7px 20px rgba(24,42,72,.045);}
[data-testid="stFileUploader"] section{background:#f7f9fd;border:1.5px dashed #b9c7df;border-radius:12px;}
/* High-contrast uploader controls: Streamlit/BaseWeb markup varies by version. */
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]),
[data-testid="stFileUploader"] button[kind]:not([title]):not([aria-label*="Help"]),
[data-testid="stFileUploader"] [data-testid="stBaseButton-secondary"],
[data-testid="stFileUploader"] [data-testid="stBaseButton-primary"]{
  background:#234a91!important;color:#ffffff!important;border:1px solid #234a91!important;
  border-radius:9px!important;font-weight:800!important;opacity:1!important;
}
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) *,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) p,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) span,
[data-testid="stFileUploader"] [data-testid^="stBaseButton"] *{
  color:#ffffff!important;fill:#ffffff!important;opacity:1!important;font-weight:800!important;
}
[data-testid="stFileUploader"] button:hover,
[data-testid="stFileUploader"] [data-testid^="stBaseButton"]:hover{
  background:#17366f!important;border-color:#17366f!important;
}
[data-testid="stFileUploader"] section,
[data-testid="stFileUploader"] section *{color:#34445f!important;}
[data-testid="stFileUploader"] [data-testid="stMarkdownContainer"] p{color:#34445f!important;opacity:1!important;}
/* Final uploader contrast override for Streamlit/BaseWeb versions */
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]),
[data-testid="stFileUploader"] button[aria-label]:not([title]):not([aria-label*="Help"]),
[data-testid="stFileUploader"] [role="button"]{
  background-color:#234a91!important;
  color:#fff!important;
  -webkit-text-fill-color:#fff!important;
  opacity:1!important;
}
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) *,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) span,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) div,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) p,
[data-testid="stFileUploader"] [role="button"] *{
  color:#fff!important;
  -webkit-text-fill-color:#fff!important;
  fill:#fff!important;
  opacity:1!important;
}
[data-testid="stFileUploader"] [data-testid*="Tooltip"],
[data-testid="stFileUploader"] [data-testid*="tooltip"],
[data-testid="stFileUploader"] button[aria-label*="Help"],
[data-testid="stFileUploader"] button[title],
[data-testid="stFileUploader"] [data-testid="stTooltipIcon"]{
  color:#234a91!important;
  -webkit-text-fill-color:#234a91!important;
  opacity:1!important;
}
[data-testid="stFileUploader"] [data-testid*="Tooltip"] svg,
[data-testid="stFileUploader"] [data-testid*="tooltip"] svg,
[data-testid="stFileUploader"] button[aria-label*="Help"] svg,
[data-testid="stFileUploader"] button[title] svg,
[data-testid="stFileUploader"] [data-testid="stTooltipIcon"] svg{
  color:#234a91!important;fill:#234a91!important;stroke:#234a91!important;opacity:1!important;
}
[data-testid="stMetric"]{background:#fff;border:1px solid var(--line);border-radius:15px;padding:17px 19px;box-shadow:0 5px 16px rgba(24,42,72,.04);}
[data-testid="stMetricLabel"]{color:var(--muted)!important;font-weight:600;}
[data-testid="stMetricValue"]{color:#334f9c!important;font-weight:800!important;}
.stButton>button,.stDownloadButton>button{border-radius:10px!important;min-height:42px;background:#425fc0!important;border:1px solid #425fc0!important;color:white!important;font-weight:700!important;padding:.55rem 1rem!important;}
.stButton>button:hover,.stDownloadButton>button:hover{background:#304b9f!important;border-color:#304b9f!important;}
.stButton>button p,.stDownloadButton>button p{color:white!important;}
[data-testid="stExpander"],[data-testid="stDataFrame"],[data-testid="stTable"]{border:1px solid var(--line);border-radius:13px;overflow:hidden;background:#fff;}
/* High-contrast analysis tabs: readable in active and inactive states. */
.stTabs [data-baseweb="tab-list"]{gap:8px;border-bottom:1px solid #cbd5e1;}
.stTabs [data-baseweb="tab"]{
  background:#e8edf5!important;border:1px solid #d5deeb!important;
  border-bottom:3px solid transparent!important;border-radius:10px 10px 0 0!important;
  padding:11px 16px!important;font-weight:700!important;color:#334155!important;
  -webkit-text-fill-color:#334155!important;opacity:1!important;
}
.stTabs [data-baseweb="tab"] *,
.stTabs [data-baseweb="tab"] p,.stTabs [data-baseweb="tab"] span{
  color:#334155!important;-webkit-text-fill-color:#334155!important;
  fill:#334155!important;opacity:1!important;font-weight:700!important;
}
.stTabs [data-baseweb="tab"]:hover{background:#dce6f5!important;border-color:#b8c8df!important;}
.stTabs [data-baseweb="tab"][aria-selected="true"],
.stTabs [data-baseweb="tab"][aria-selected="true"]:hover{
  background:#dbe7ff!important;border:1px solid #9db7ed!important;
  border-bottom:3px solid #3159ad!important;color:#173b82!important;
  -webkit-text-fill-color:#173b82!important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] *,
.stTabs [data-baseweb="tab"][aria-selected="true"] p,
.stTabs [data-baseweb="tab"][aria-selected="true"] span{
  color:#173b82!important;-webkit-text-fill-color:#173b82!important;
  fill:#173b82!important;opacity:1!important;
}
/* Consistent, accessible button text and keyboard focus. */
.stButton>button,.stDownloadButton>button,[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]){
  color:#fff!important;-webkit-text-fill-color:#fff!important;
  font-weight:700!important;opacity:1!important;
  box-shadow:0 2px 5px rgba(30,55,100,.12);
}
.stButton>button *,.stDownloadButton>button *,
[data-testid="stFileUploader"] button:not([title]):not([aria-label*="Help"]) *{
  color:inherit!important;-webkit-text-fill-color:inherit!important;
  fill:currentColor!important;opacity:1!important;
}
.stButton>button:focus-visible,.stDownloadButton>button:focus-visible,
[data-testid="stFileUploader"] button:focus-visible,
.stTabs [data-baseweb="tab"]:focus-visible{
  outline:3px solid #8fb4ff!important;outline-offset:2px!important;
}
/* Keep uploader help/tooltip icons dark and distinct from the Browse button. */
[data-testid="stFileUploader"] [data-testid*="Tooltip"],
[data-testid="stFileUploader"] [data-testid*="tooltip"],
[data-testid="stFileUploader"] [aria-label*="Help"],
[data-testid="stFileUploader"] [title]{
  color:#294b83!important;-webkit-text-fill-color:#294b83!important;opacity:1!important;
}
[data-testid="stFileUploader"] [data-testid*="Tooltip"] svg,
[data-testid="stFileUploader"] [data-testid*="tooltip"] svg,
[data-testid="stFileUploader"] [aria-label*="Help"] svg,
[data-testid="stFileUploader"] [title] svg,
[data-testid="stFileUploader"] button[title] svg,
[data-testid="stFileUploader"] button[aria-label*="Help"] svg,
[data-testid="stFileUploader"] [data-testid="stTooltipIcon"] svg{
  color:#294b83!important;fill:none!important;stroke:#294b83!important;opacity:1!important;
}
[data-testid="stAlert"]{border-radius:12px;}
h1,h2,h3{letter-spacing:-.35px;}p,li{line-height:1.65;}
hr{border-color:var(--line)!important;}
@media(max-width:900px){.block-container{padding:1rem 1rem 2rem}.dashboard-hero{padding:25px 22px}.dashboard-hero h1{font-size:1.7rem!important}.section-intro{display:block;}}
</style>""",unsafe_allow_html=True)

# DASHBOARD HERO
st.markdown("""
<div class="dashboard-hero">
  <div class="hero-eyebrow">SOFTWARE INTELLIGENCE WORKSPACE</div>
  <h1>AI Code Architect</h1>
  <p>Turn source code into clear structure. Analyze Python and Java, inspect project dependencies, and explore architecture diagrams from one workspace.</p>
  <div class="hero-tags"><span class="hero-tag">🐍 Python analysis</span><span class="hero-tag">☕ Java analysis</span><span class="hero-tag">⌘ Project architecture</span><span class="hero-tag">⇩ Exportable reports</span></div>
</div>
<div class="section-intro"><div><h2>Analysis workspace</h2><p>Choose a project or a single source file to get started.</p></div></div>
""",unsafe_allow_html=True)

# SIDEBAR NAVIGATION
with st.sidebar:
    st.markdown("# ◈ Code Architect")
    st.caption("SEMANTIC ANALYSIS PLATFORM")
    st.divider()
    st.markdown("### WORKSPACE")
    page = st.radio("Choose a section",["Code Analyzer","About Project"],label_visibility="collapsed")
    st.divider()
    st.markdown("### LANGUAGES")
    st.markdown("🐍  **Python**")
    st.markdown("☕  **Java**")
    st.divider()
    st.caption("Analyze · Understand · Visualize")

# ==================================================

# ABOUT PROJECT PAGE

# ==================================================

if page == "About Project":

    st.header("About the Project")

    st.write(

        """

        AI-Driven Semantic Code Analysis and Automated Software

        Architecture Modeling System helps developers understand

        source code structure and visualize software relationships.

        """

    )

    st.subheader("Main Features")

    st.markdown(

        """

        \\- Python source code analysis

        \\- Java source code analysis

        \\- Class and function detection

        \\- Import identification

        \\- Relationship detection

        \\- Architecture diagram generation

        \\- Rule-based code explanation

        \\- Downloadable analysis reports

        """

    )

    st.info(

        "Upload Python or Java source files in the Code Analyzer section."

    )

# ==================================================

# MAIN CODE ANALYZER

# ==================================================

else:

    st.markdown("<div class='panel-heading'>01 / FULL PROJECT ANALYSIS</div>", unsafe_allow_html=True)
    st.caption("Upload a ZIP to map dependencies and class structure across multiple files.")

    # --------------------------------------------------

    # MULTI-FILE PROJECT ANALYSIS

    # --------------------------------------------------

    st.subheader("📁 Analyze an Entire Project")

    project_zip = st.file_uploader(

        "Upload project as a ZIP file",

        type=["zip"],

        help="ZIP should contain .py and/or .java source files."

    )

    if project_zip is not None:

        try:

            source_files = {}

            total_uncompressed_size = 0

            max_files = 200

            max_total_size = 20 * 1024 * 1024

            with zipfile.ZipFile(BytesIO(project_zip.getvalue())) as archive:

                for item in archive.infolist():

                    if item.is_dir():

                        continue

                    # Ignore operating-system metadata and hidden folders.

                    parts = Path(item.filename).parts

                    if any(part.startswith(".") or part == "__MACOSX" for part in parts):

                        continue

                    extension = Path(item.filename).suffix.lower()

                    if extension not in {".py", ".java"}:

                        continue

                    if len(source_files) >= max_files:

                        st.warning(f"Only the first {max_files} supported source files are analyzed.")

                        break

                    total_uncompressed_size += item.file_size

                    if total_uncompressed_size > max_total_size:

                        raise ValueError("The ZIP contains more than 20 MB of supported source files.")

                    if item.file_size > 2 * 1024 * 1024:

                        st.warning(f"Skipped {item.filename}: file is larger than 2 MB.")

                        continue

                    try:

                        source_files[item.filename] = archive.read(item).decode("utf-8")

                    except UnicodeDecodeError:

                        st.warning(f"Skipped {item.filename}: it is not UTF-8 text.")

            if not source_files:

                st.warning("No readable Python (.py) or Java (.java) files were found in this ZIP.")

            else:

                st.info(f"Found {len(source_files)} supported source file(s). Analyzing project...")

                project_result = analyze_project(source_files)

                if project_result.get("error"):

                    st.error(project_result["error"])

                else:

                    st.success("Multi-file project analysis completed.")

                    project_files = project_result.get("files", [])

                    project_dependencies = project_result.get("dependencies", [])

                    project_errors = project_result.get("errors", [])

                    metric_a, metric_b, metric_c = st.columns(3)

                    metric_a.metric("Source files", len(project_files))

                    metric_b.metric("Dependencies", len(project_dependencies))

                    metric_c.metric("Analysis warnings", len(project_errors))

                    st.subheader("📄 Files analyzed")

                    st.write(project_files)

                    st.subheader("🔗 Cross-file relationships")

                    if project_dependencies:

                        st.dataframe(project_dependencies, use_container_width=True)

                    else:

                        st.info(

                            "No cross-file dependencies were detected. "

                            "This can happen when files do not import, inherit from, "

                            "or create objects from classes in other uploaded files."

                        )

                    st.subheader("🧭 File dependency summary")

                    for detail in project_result.get("file_details", []):

                        with st.expander(detail["filename"]):

                            if detail["dependencies"]:

                                for dependency in detail["dependencies"]:

                                    st.markdown(f"- \`{dependency}\`")

                            else:

                                st.caption("No outgoing file dependencies detected.")

                    # --------------------------------------------------

                    # PROJECT-LEVEL ARCHITECTURE DIAGRAM

                    # --------------------------------------------------

                    st.subheader("🏗️ Project Architecture Diagram")

                    st.caption(

                        "This diagram shows source files and the cross-file "

                        "dependencies detected by the project analyzer."

                    )

                    try:

                        project_diagram = create_project_architecture_diagram(

                            project_files,

                            project_dependencies

                        )

                        st.image(

                            project_diagram,

                            caption="Project File Dependency Architecture"

                        )

                        st.download_button(

                            "⬇️ Download Project Architecture Diagram",

                            data=project_diagram,

                            file_name="project_architecture.png",

                            mime="image/png",

                            key="project_architecture_download"

                        )

                    except Exception as diagram_error:

                        st.error(

                            f"Could not create the project architecture diagram: "

                            f"{diagram_error}"

                        )

                    st.subheader("📖 Understand Your Project Architecture")

                    project_explanation = explain_project_architecture(

                        project_files,

                        project_dependencies,

                        project_errors

                    )

                    with st.container(border=True):

                        st.markdown(project_explanation)

                    # --------------------------------------------------

                    # COMBINED CLASS-LEVEL UML-STYLE DIAGRAM

                    # --------------------------------------------------

                    st.subheader("🧩 Combined Class-Level UML Diagram")

                    st.caption(

                        "Classes are extracted from all Python and Java files in the ZIP. "

                        "This is a static UML-style approximation."

                    )

                    try:

                        combined_uml_png, combined_classes = create_combined_class_uml(source_files)

                        if combined_uml_png:

                            st.image(combined_uml_png, caption="Combined project class diagram")

                            st.download_button(

                                "⬇️ Download Combined UML Diagram",

                                data=combined_uml_png,

                                file_name="combined_project_uml.png",

                                mime="image/png",

                                key="combined_project_uml_download"

                            )

                        else:

                            st.info("No class declarations were found in the uploaded source files.")

                        st.subheader("📖 Explanation of the Combined UML")

                        st.markdown(explain_combined_class_uml(combined_classes))

                    except Exception as uml_error:

                        st.error(f"Could not generate the combined class diagram: {uml_error}")

                    if project_errors:

                        with st.expander("⚠️ Files with warnings or parsing errors"):

                            for warning in project_errors:

                                st.warning(warning)

                    project_report = [

                        "MULTI-FILE PROJECT ANALYSIS",

                        "===========================",

                        "",

                        f"Files analyzed: {len(project_files)}",

                        f"Dependencies detected: {len(project_dependencies)}",

                        "",

                        "FILES",

                        "-----",

                        *project_files,

                        "",

                        "DEPENDENCIES",

                        "------------",

                    ]

                    for dependency in project_dependencies:

                        project_report.append(

                            f"{dependency['source']} --{dependency['relationship']}--> "

                            f"{dependency['target']}"

                        )

                    project_report.extend([

                        "",

                        "PROJECT ARCHITECTURE EXPLANATION",

                        "--------------------------------",

                        project_explanation,

                        "",

                        "WARNINGS",

                        "--------",

                        *project_errors

                    ])

                    st.download_button(

                        "⬇️ Download Project Analysis Report",

                        data="\n".join(project_report),

                        file_name="project_dependency_report.txt",

                        mime="text/plain",

                        key="project_report_download"

                    )

        except zipfile.BadZipFile:

            st.error("This ZIP file is invalid or damaged. Please create a new ZIP and try again.")

        except Exception as error:

            st.error(f"Project analysis could not be completed: {error}")

    st.divider()

    st.markdown("<div class='panel-heading'>02 / SINGLE FILE ANALYSIS</div>", unsafe_allow_html=True)
    st.caption("Inspect one Python or Java file, generate its architecture diagram, and export a report.")
    st.subheader("🔬 Analyze a Single Source File")

    uploaded_file = st.file_uploader(

        "Upload your source code",

        type=["py", "java"],

        help="Upload a Python (.py) or Java (.java) file."

    )

    if uploaded_file is not None:

        try:

            source_code = uploaded_file.getvalue().decode("utf-8")

        except UnicodeDecodeError:

            st.error(

                "Unable to read the file. Please upload a UTF-8 source file."

            )

            st.stop()

        extension = uploaded_file.name.rsplit(".", 1)[-1].lower()

        language = "Java" if extension == "java" else "Python"

        st.success(f"Successfully uploaded: {uploaded_file.name}")

        st.info(f"Detected Programming Language: {language}")

        with st.expander("📄 View Uploaded Source Code"):

            st.code(source_code, language=language.lower())

        # --------------------------------------------------

        # SEMANTIC CODE ANALYSIS

        # --------------------------------------------------

        st.header("🔍 Semantic Code Analysis")

        try:

            if language == "Java":

                result = analyze_java_code(source_code)

            else:

                result = analyze_code(source_code)

            if not isinstance(result, dict):

                raise TypeError(

                    "The analyzer returned an unexpected result format."

                )

        except Exception as error:

            result = {

                "error": f"Analysis failed: {error}",

                "classes": [],

                "functions": [],

                "imports": [],

                "relationships": []

            }

        if result.get("error"):

            st.error(result["error"])

            classes = []

            functions = []

            imports = []

            relationships = []

        else:

            classes = result.get("classes", []) or []

            functions = result.get("functions", []) or []

            imports = result.get("imports", []) or []

            relationships = result.get("relationships", []) or []

            st.success("Code analysis completed successfully!")

            # --------------------------------------------------

            # METRIC CARDS

            # --------------------------------------------------

            st.subheader("Analysis Overview")

            col1, col2, col3 = st.columns(3)

            with col1:

                st.metric("🏛️ Classes", len(classes))

            with col2:

                st.metric("⚙️ Methods / Functions", len(functions))

            with col3:

                st.metric("📦 Imports", len(imports))

            # --------------------------------------------------

            # ANALYSIS TABS

            # --------------------------------------------------

            tab1, tab2, tab3, tab4 = st.tabs(

                [

                    "🏛️ Classes",

                    "⚙️ Methods",

                    "📦 Imports",

                    "🔗 Relationships"

                ]

            )

            with tab1:

                st.subheader("Detected Classes")

                if classes:

                    for name in classes:

                        st.markdown(f"- \`{name}\`")

                else:

                    st.info("No classes found.")

            with tab2:

                st.subheader("Detected Methods and Functions")

                if functions:

                    for name in functions:

                        st.markdown(f"- \`{name}\`")

                else:

                    st.info("No methods or functions found.")

            with tab3:

                st.subheader("Detected Imports")

                if imports:

                    for name in imports:

                        st.markdown(f"- \`{name}\`")

                else:

                    st.info("No imports found.")

            with tab4:

                st.subheader("Detected Relationships")

                if relationships:

                    for relationship in relationships:

                        st.markdown(f"- {relationship}")

                else:

                    st.info("No relationships found.")

            # --------------------------------------------------

            # SOFTWARE ARCHITECTURE DIAGRAM

            # --------------------------------------------------

            st.header("🏗️ Software Architecture Diagram")

            diagram_generated = False

            png_data = None

            try:

                png_data = generate_diagram(

                    source_code,

                    language.lower()

                )

                if png_data:

                    st.image(

                        png_data,

                        caption=f"{language} UML Architecture Diagram"

                    )

                    diagram_generated = True

                    st.subheader("Diagram Legend")

                    col1, col2, col3, col4 = st.columns(4)

                    col1.markdown("🔵 **Class**")

                    col2.markdown("🟡 **Method**")

                    col3.markdown("🟢 **Function / Field**")

                    col4.markdown("🟣 **Interface**")

                    st.download_button(

                        label="⬇️ Download Architecture Diagram",

                        data=png_data,

                        file_name=(

                            f"{uploaded_file.name.rsplit('.', 1)[0]}"

                            "_architecture.png"

                        ),

                        mime="image/png",

                        key="diagram_download"

                    )

                    st.success(

                        "Architecture diagram generated successfully!"

                    )

                else:

                    st.warning(

                        "The diagram generator did not return an image."

                    )

            except Exception as error:

                st.error(f"Could not generate diagram: {error}")

            # --------------------------------------------------

            # UML DIAGRAM EXPLANATION

            # --------------------------------------------------

            st.subheader("📖 Understand Your UML Diagram")

            uml_explanation = explain_uml_diagram(

                classes,

                functions,

                relationships,

                imports

            )

            with st.container(border=True):

                st.markdown(uml_explanation)

            # --------------------------------------------------

            # CODE EXPLANATION

            # --------------------------------------------------

            st.header("🧠 Code Explanation")

            try:

                if language == "Python":

                    explanation = explain_code(source_code)

                else:

                    explanation = explain_java_code(source_code)

            except Exception as error:

                explanation = (

                    f"Code explanation could not be generated: {error}"

                )

            with st.container(border=True):

                st.markdown(explanation)

            # --------------------------------------------------

            # DOWNLOAD ANALYSIS REPORT

            # --------------------------------------------------

            st.header("📥 Download Analysis Report")

            report = f"""

AI-DRIVEN SEMANTIC CODE ANALYSIS

\\================================

Uploaded File: {uploaded_file.name}

Programming Language: {language}

CLASSES

\\-------

{chr(10).join(str(item) for item in classes) or 'No classes found.'}

METHODS / FUNCTIONS

\\-------------------

{chr(10).join(str(item) for item in functions) or 'No methods or functions found.'}

IMPORTS

\\-------

{chr(10).join(str(item) for item in imports) or 'No imports found.'}

RELATIONSHIPS

\\-------------

{chr(10).join(str(item) for item in relationships) or 'No relationships found.'}

UML DIAGRAM EXPLANATION

\\----------------------

{uml_explanation}

CODE EXPLANATION

\\----------------

{explanation}

"""

            st.download_button(

                label="⬇️ Download Complete Analysis Report",

                data=report,

                file_name=(

                    f"{uploaded_file.name.rsplit('.', 1)[0]}"

                    "_analysis_report.txt"

                ),

                mime="text/plain",

                key="report_download"

            )

    else:

        st.html(

            textwrap.dedent("""

            <div class="upload-placeholder">

                <h2>📂 Ready to Analyze Your Code?</h2>

                <p>

                    Upload a Python or Java source file to discover

                    its classes, functions, dependencies and architecture.

                </p>

            </div>

            """)

        )

# ==================================================

# FOOTER

# ==================================================

st.divider()

st.html(

    textwrap.dedent("""

    <div style="text-align:center; color:#64748b; padding:15px;">

        AI Code Architect | Semantic Code Analysis &

        Automated Software Architecture Modeling

    </div>

    """)

)
