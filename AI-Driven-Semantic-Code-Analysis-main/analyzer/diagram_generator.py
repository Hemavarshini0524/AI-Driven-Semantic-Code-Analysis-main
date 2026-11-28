
import ast
import javalang
import networkx as nx
import matplotlib.pyplot as plt
import textwrap
from io import BytesIO


def create_graph_image(graph, title="Software Architecture"):
    """Render a UML class diagram with class compartments and routed relationships."""
    from matplotlib.patches import FancyBboxPatch, Rectangle, FancyArrowPatch
    from matplotlib.lines import Line2D

    if len(graph.nodes) == 0:
        graph.add_node("No components found", kind="File")

    class_nodes = sorted(
        [n for n, d in graph.nodes(data=True)
         if d.get("kind") in {"Class", "Interface"}],
        key=str
    )

    # Fold member nodes into their owning UML class.
    groups = []
    assigned = set(class_nodes)
    for class_name in class_nodes:
        fields, methods = [], []
        prefix = f"{class_name}."
        for node, data in graph.nodes(data=True):
            if node in assigned or not str(node).startswith(prefix):
                continue
            member = str(node)[len(prefix):]
            if data.get("kind") == "Field":
                fields.append(member)
                assigned.add(node)
            elif data.get("kind") == "Method":
                methods.append(member)
                assigned.add(node)
        groups.append({
            "name": str(class_name),
            "kind": graph.nodes[class_name].get("kind", "Class"),
            "fields": sorted(set(fields)),
            "methods": sorted(set(methods)),
        })

    standalone = sorted([str(n) for n in graph.nodes if n not in assigned], key=str)

    # UML card sizing: fixed width, height based on actual member count.
    card_w, header_h, line_h = 5.0, 0.66, 0.34
    pad = 0.24
    for item in groups:
        item["field_lines"] = [textwrap.fill("− " + x, width=38) for x in item["fields"]]
        item["method_lines"] = [textwrap.fill("+ " + x + "()", width=38) for x in item["methods"]]
        item["field_rows"] = sum(x.count("\n") + 1 for x in item["field_lines"])
        item["method_rows"] = sum(x.count("\n") + 1 for x in item["method_lines"])
        item["height"] = (header_h + pad
                          + max(1, item["field_rows"]) * line_h + pad
                          + max(1, item["method_rows"]) * line_h + pad)

    if not groups:
        groups = [{
            "name": n, "kind": graph.nodes[n].get("kind", "File"),
            "fields": [], "methods": [], "field_lines": [],
            "method_lines": [], "field_rows": 0, "method_rows": 0,
            "height": 1.55
        } for n in standalone]
        standalone = []

    # Spacious, balanced placement. Three-class projects use a clear hub-and-
    # collaborators composition; larger projects use a two-column grid.
    col_gap, row_gap = 3.2, 1.8
    centers, bounds = {}, {}
    if len(groups) == 3:
        hub, lower = groups[0], groups[1:]
        hub_top = 0.0
        hub_bottom = hub_top - hub["height"]
        centers[hub["name"]] = (0.0, (hub_top + hub_bottom) / 2)
        bounds[hub["name"]] = (-card_w/2, hub_bottom, card_w/2, hub_top)

        lower_top = hub_bottom - row_gap
        lower_xs = [-(card_w + col_gap)/2, (card_w + col_gap)/2]
        for item, cx in zip(lower, lower_xs):
            btm = lower_top - item["height"]
            centers[item["name"]] = (cx, (lower_top + btm)/2)
            bounds[item["name"]] = (cx-card_w/2, btm, cx+card_w/2, lower_top)
        rows = [groups[:1], lower]
        row_tops = [hub_top, lower_top]
        row_heights = [hub["height"], max(x["height"] for x in lower)]
        cols = 2
    else:
        cols = 2 if len(groups) > 1 else 1
        xs = [(i-(cols-1)/2)*(card_w+col_gap) for i in range(cols)]
        rows = [groups[i:i+cols] for i in range(0, len(groups), cols)]
        row_heights = [max(x["height"] for x in row) for row in rows]
        row_tops, cursor = [], 0.0
        for h in row_heights:
            row_tops.append(cursor)
            cursor -= h + row_gap
        for i, item in enumerate(groups):
            r, c = divmod(i, cols)
            cx, top = xs[c], row_tops[r]
            btm = top-item["height"]
            centers[item["name"]] = (cx, (top+btm)/2)
            bounds[item["name"]] = (cx-card_w/2, btm, cx+card_w/2, top)

    if standalone:
        stand_y = min(b[1] for b in bounds.values()) - 1.5
        for i, n in enumerate(standalone):
            centers[n] = ((i-(len(standalone)-1)/2)*3.2, stand_y)

    # Aggregate member-level links into class-level relationships.
    rel_order = ("inherits", "implements", "composes", "depends on", "creates", "calls")
    class_names = {x["name"] for x in groups}

    def owner(node):
        candidates = [n for n in class_names if str(node).startswith(n + ".")]
        return max(candidates, key=len) if candidates else None

    links = {}
    for u, v, data in graph.edges(data=True):
        rel = str(data.get("label", "")).strip()
        if rel not in rel_order:
            continue
        a = str(u) if str(u) in class_names else owner(u)
        b = str(v) if str(v) in class_names else owner(v)
        if a and b and a != b:
            links.setdefault((a, b), set()).add(rel)

    # Figure bounds are computed from cards plus routing margins.
    left = min(b[0] for b in bounds.values()) - 1.4
    right = max(b[2] for b in bounds.values()) + 1.4
    top = max(b[3] for b in bounds.values()) + 1.0
    bottom = min(b[1] for b in bounds.values()) - 1.4
    if standalone:
        bottom = min(bottom, stand_y - 1.0)

    fig_w = max(11, right-left)
    fig_h = max(6.5, (top-bottom)*0.78)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    fig.patch.set_facecolor("#f8fafc")
    ax.set_facecolor("#f8fafc")
    ax.set_title(title, fontsize=17, fontweight="bold", color="#172554", pad=22)

    # Draw relationship paths first so cards remain visually on top.
    # UML conventions: hollow triangle for inheritance/realization, filled
    # diamond for composition, dashed open arrows for dependencies.
    for (src, dst), rels in sorted(links.items()):
        sx, sy = centers[src]
        tx, ty = centers[dst]
        sb, tb = bounds[src], bounds[dst]
        rels = [r for r in rel_order if r in rels]

        horizontal = abs(tx-sx) >= abs(ty-sy)
        for idx, rel in enumerate(rels):
            lane = (idx-(len(rels)-1)/2) * 0.82

            if horizontal:
                # Route through the clear corridor between facing side walls.
                if tx > sx:
                    p0 = (sb[2], sy+lane)
                    p1 = (tb[0], ty+lane)
                else:
                    p0 = (sb[0], sy+lane)
                    p1 = (tb[2], ty+lane)
                path = [p0, p1]
                label_pos = ((p0[0]+p1[0])/2, (p0[1]+p1[1])/2 + 0.32)
            else:
                # Orthogonal elbow route in the open gap between rows.
                if ty > sy:
                    start = (sx, sb[3])
                    end = (tx, tb[1])
                else:
                    start = (sx, sb[1])
                    end = (tx, tb[3])
                mid_y = (start[1]+end[1])/2 + lane
                # Give each incoming relationship its own vertical lane so
                # connectors do not merge into a shared junction.
                lane_x = tx + (0.95 if sx > tx else -0.95) + lane
                path = [start, (start[0], mid_y), (lane_x, mid_y), (lane_x, end[1]), end]
                label_pos = ((start[0]+lane_x)/2, mid_y+0.32)

            # Draw the route as orthogonal segments.
            linestyle = "--" if rel in {"depends on", "creates", "calls"} else "-"
            color = "#475569"
            for a, b in zip(path[:-1], path[1:-1]):
                ax.add_line(Line2D([a[0], b[0]], [a[1], b[1]],
                                   color=color, linewidth=1.55,
                                   linestyle=linestyle, zorder=6))
            a, b = path[-2], path[-1]
            if rel in {"inherits", "implements"}:
                arrowstyle = "-|>"
                mutation = 15
                face = "white"  # UML hollow generalization/realization head
            else:
                arrowstyle = "-|>"
                mutation = 12
                face = "white" if rel in {"depends on", "creates", "calls"} else color
            if rel == "composes":
                # UML composition diamond belongs at the owning/source class.
                ax.scatter([path[0][0]], [path[0][1]], marker="D", s=34,
                           facecolor=color, edgecolor=color, zorder=7)
            ax.add_patch(FancyArrowPatch(
                a, b, arrowstyle=arrowstyle, mutation_scale=mutation,
                linewidth=1.55, linestyle=linestyle, edgecolor=color,
                facecolor=face, shrinkA=5, shrinkB=7, zorder=6
            ))
            ax.text(label_pos[0], label_pos[1], rel,
                    ha="center", va="center", fontsize=7.5,
                    color="#334155", fontweight="semibold",
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="#f8fafc",
                              edgecolor="#cbd5e1", linewidth=0.6),
                    zorder=6)

    # UML class compartments.
    for item in groups:
        name = item["name"]
        l, b, r, t = bounds[name]
        header_color = "#dbeafe" if item["kind"] == "Interface" else "#dcecf7"
        ax.add_patch(FancyBboxPatch(
            (l, b), card_w, item["height"],
            boxstyle="round,pad=0.035,rounding_size=0.08",
            facecolor="white", edgecolor="#334155", linewidth=1.5, zorder=3
        ))
        ax.add_patch(Rectangle(
            (l, t-header_h), card_w, header_h,
            facecolor=header_color, edgecolor="#334155",
            linewidth=1.1, zorder=4
        ))
        heading = ("«interface» " if item["kind"] == "Interface" else "") + name
        ax.text((l+r)/2, t-header_h/2, heading,
                ha="center", va="center", fontsize=10,
                fontweight="bold", color="#0f172a", zorder=5)

        y = t-header_h-pad
        fh = max(1, item["field_rows"])*line_h
        ax.text(l+0.22, y-fh/2, "\n".join(item["field_lines"]) or " ",
                ha="left", va="center", fontsize=8.5,
                color="#1e293b", linespacing=1.2, zorder=5)
        y -= fh+pad
        divider_y = y+pad/2
        ax.plot([l, r], [divider_y, divider_y],
                color="#94a3b8", linewidth=0.9, zorder=5)
        mh = max(1, item["method_rows"])*line_h
        ax.text(l+0.22, y-mh/2, "\n".join(item["method_lines"]) or " ",
                ha="left", va="center", fontsize=8.5,
                color="#1e293b", linespacing=1.2, zorder=5)

    for n in standalone:
        x, y = centers[n]
        ax.text(x, y, textwrap.fill(n, 26), ha="center", va="center",
                fontsize=8.5, color="#1e293b",
                bbox=dict(boxstyle="round,pad=0.5", facecolor="#e2e8f0",
                          edgecolor="#475569", linewidth=1.2), zorder=5)

    ax.set_xlim(left, right)
    ax.set_ylim(bottom, top)
    ax.set_aspect("equal", adjustable="datalim")
    ax.axis("off")
    fig.tight_layout(pad=1.5)

    image_buffer = BytesIO()
    fig.savefig(image_buffer, format="png", dpi=220,
                bbox_inches="tight", facecolor="#f8fafc")
    plt.close(fig)
    image_buffer.seek(0)
    return image_buffer.getvalue()


def generate_python_graph(source_code):
    tree = ast.parse(source_code)
    graph = nx.DiGraph()

    class_names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    }

    # Create class nodes and inheritance relationships
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            graph.add_node(node.name, kind="Class")

            for base in node.bases:
                if isinstance(base, ast.Name):
                    graph.add_node(base.id, kind="Class")
                    graph.add_edge(
                        node.name,
                        base.id,
                        label="inherits"
                    )

            # Add methods
            for item in node.body:
                if isinstance(
                    item,
                    (ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    method_id = f"{node.name}.{item.name}"

                    graph.add_node(method_id, kind="Method")
                    graph.add_edge(
                        node.name,
                        method_id,
                        label="contains"
                    )

    # Add standalone functions
    for node in tree.body:
        if isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            graph.add_node(node.name, kind="Function")

    # Analyze class methods
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        class_name = node.name

        for method in node.body:
            if not isinstance(
                method,
                (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                continue

            current = f"{class_name}.{method.name}"
            variable_types = {}

            # Detect object creation and attribute composition
            for child in ast.walk(method):
                if isinstance(child, ast.Assign):
                    if isinstance(child.value, ast.Call):
                        if isinstance(child.value.func, ast.Name):
                            target_class = child.value.func.id

                            if target_class in class_names:
                                for target in child.targets:
                                    if isinstance(target, ast.Name):
                                        variable_types[target.id] = target_class

                                    elif (
                                        isinstance(target, ast.Attribute)
                                        and isinstance(target.value, ast.Name)
                                        and target.value.id == "self"
                                    ):
                                        field_id = (
                                            f"{class_name}.{target.attr}"
                                        )
                                        graph.add_node(
                                            field_id,
                                            kind="Field"
                                        )
                                        graph.add_edge(
                                            class_name,
                                            field_id,
                                            label="contains"
                                        )
                                        graph.add_edge(
                                            class_name,
                                            target_class,
                                            label="composes"
                                        )

                                graph.add_edge(
                                    current,
                                    target_class,
                                    label="creates"
                                )

                # Detect self.method() calls
                if isinstance(child, ast.Call):
                    if isinstance(child.func, ast.Attribute):
                        if isinstance(child.func.value, ast.Name):
                            object_name = child.func.value.id
                            method_name = child.func.attr

                            if object_name == "self":
                                target = f"{class_name}.{method_name}"

                                if target in graph.nodes:
                                    graph.add_edge(
                                        current,
                                        target,
                                        label="calls"
                                    )

                            elif object_name in variable_types:
                                target_class = variable_types[object_name]
                                target = f"{target_class}.{method_name}"

                                if target in graph.nodes:
                                    graph.add_edge(
                                        current,
                                        target,
                                        label="calls"
                                    )

    # Analyze standalone functions
    for node in tree.body:
        if not isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue

        function_name = node.name
        variable_types = {}

        for child in ast.walk(node):
            if isinstance(child, ast.Assign):
                if isinstance(child.value, ast.Call):
                    if isinstance(child.value.func, ast.Name):
                        target_class = child.value.func.id

                        if target_class in class_names:
                            for target in child.targets:
                                if isinstance(target, ast.Name):
                                    variable_types[target.id] = target_class

                            graph.add_edge(
                                function_name,
                                target_class,
                                label="creates"
                            )

            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Attribute):
                    if isinstance(child.func.value, ast.Name):
                        object_name = child.func.value.id

                        if object_name in variable_types:
                            target_class = variable_types[object_name]
                            target = (
                                f"{target_class}.{child.func.attr}"
                            )

                            if target in graph.nodes:
                                graph.add_edge(
                                    function_name,
                                    target,
                                    label="calls"
                                )

    return graph


def generate_java_graph(source_code):
    tree = javalang.parse.parse(source_code)
    graph = nx.DiGraph()

    class_names = set()
    interface_names = set()

    # Identify Java classes
    for _, node in tree.filter(javalang.tree.ClassDeclaration):
        class_names.add(node.name)

    # Identify Java interfaces
    for _, node in tree.filter(javalang.tree.InterfaceDeclaration):
        interface_names.add(node.name)

    # Add classes and relationships
    for _, node in tree.filter(javalang.tree.ClassDeclaration):
        class_name = node.name
        graph.add_node(class_name, kind="Class")

        if node.extends:
            parent = node.extends.name
            graph.add_node(parent, kind="Class")
            graph.add_edge(
                class_name,
                parent,
                label="inherits"
            )

        if node.implements:
            for interface in node.implements:
                graph.add_node(
                    interface.name,
                    kind="Interface"
                )
                graph.add_edge(
                    class_name,
                    interface.name,
                    label="implements"
                )

        # Detect fields and their types
        field_types = {}

        for field in node.fields:
            field_type = field.type.name

            for declarator in field.declarators:
                field_id = f"{class_name}.{declarator.name}"

                graph.add_node(field_id, kind="Field")
                graph.add_edge(
                    class_name,
                    field_id,
                    label="contains"
                )

                field_types[declarator.name] = field_type

                if field_type in class_names:
                    graph.add_edge(
                        class_name,
                        field_type,
                        label="composes"
                    )

        # Add methods
        for method in node.methods:
            method_id = f"{class_name}.{method.name}"

            graph.add_node(method_id, kind="Method")
            graph.add_edge(
                class_name,
                method_id,
                label="contains"
            )

            analyze_java_member(
                graph,
                method,
                method_id,
                class_name,
                class_names,
                field_types
            )

        # Add constructors
        for constructor in node.constructors:
            constructor_id = (
                f"{class_name}.{constructor.name}"
            )

            graph.add_node(constructor_id, kind="Method")
            graph.add_edge(
                class_name,
                constructor_id,
                label="contains"
            )

            analyze_java_member(
                graph,
                constructor,
                constructor_id,
                class_name,
                class_names,
                field_types
            )

    # Add interfaces and their methods
    for _, node in tree.filter(javalang.tree.InterfaceDeclaration):
        graph.add_node(node.name, kind="Interface")

        for method in node.methods:
            method_id = f"{node.name}.{method.name}"

            graph.add_node(method_id, kind="Method")
            graph.add_edge(
                node.name,
                method_id,
                label="declares"
            )

    return graph


def analyze_java_member(
    graph,
    member,
    member_id,
    class_name,
    class_names,
    field_types
):
    variable_types = dict(field_types)

    if not member.body:
        return

    # Detect local variable declarations
    for _, declaration in member.filter(
        javalang.tree.LocalVariableDeclaration
    ):
        variable_type = declaration.type.name

        for declarator in declaration.declarators:
            variable_types[declarator.name] = variable_type

            if variable_type in class_names:
                graph.add_edge(
                    member_id,
                    variable_type,
                    label="depends on"
                )

    # Detect object creation
    for _, creator in member.filter(
        javalang.tree.ClassCreator
    ):
        target_class = creator.type.name

        graph.add_node(target_class, kind="Class")
        graph.add_edge(
            member_id,
            target_class,
            label="creates"
        )

    # Detect method calls
    for _, invocation in member.filter(
        javalang.tree.MethodInvocation
    ):
        qualifier = invocation.qualifier

        if qualifier == "this":
            target = f"{class_name}.{invocation.member}"

            if target in graph.nodes:
                graph.add_edge(
                    member_id,
                    target,
                    label="calls"
                )

        elif qualifier in variable_types:
            target_class = variable_types[qualifier]
            target = f"{target_class}.{invocation.member}"

            if target in graph.nodes:
                graph.add_edge(
                    member_id,
                    target,
                    label="calls"
                )


def generate_diagram(source_code, language="python"):
    language = language.lower()

    if language == "python":
        graph = generate_python_graph(source_code)

    elif language == "java":
        graph = generate_java_graph(source_code)

    else:
        raise ValueError(
            "Unsupported language. Use 'python' or 'java'."
        )

    title = f"{language.title()} Software Architecture"

    return create_graph_image(graph, title)
