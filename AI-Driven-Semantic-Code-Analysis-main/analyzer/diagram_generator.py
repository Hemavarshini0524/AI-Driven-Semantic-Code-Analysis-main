
import ast
import javalang
import networkx as nx
import matplotlib.pyplot as plt
import textwrap
from io import BytesIO


def create_graph_image(graph, title="Software Architecture"):
    """Render a UML-style class diagram with members inside their owning class."""
    from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

    if len(graph.nodes) == 0:
        graph.add_node("No components found", kind="File")

    class_nodes = sorted(
        [n for n, d in graph.nodes(data=True)
         if d.get("kind") in {"Class", "Interface"}],
        key=str
    )

    # Collect fields and methods inside each class card. The analyzers use
    # ClassName.member as the stable member-node naming convention.
    groups = []
    assigned = set(class_nodes)
    for class_name in class_nodes:
        fields, methods = [], []
        prefix = f"{class_name}."
        for node, data in graph.nodes(data=True):
            if node in assigned or not str(node).startswith(prefix):
                continue
            kind = data.get("kind")
            member_name = str(node)[len(prefix):]
            if kind == "Field":
                fields.append(member_name)
                assigned.add(node)
            elif kind == "Method":
                methods.append(member_name)
                assigned.add(node)
        groups.append({
            "name": str(class_name),
            "kind": graph.nodes[class_name].get("kind", "Class"),
            "fields": sorted(set(fields)),
            "methods": sorted(set(methods)),
        })

    standalone = sorted(
        [str(n) for n in graph.nodes if n not in assigned],
        key=str
    )

    # Card dimensions adapt to member counts and longest labels.
    card_w = 4.8
    header_h = 0.62
    line_h = 0.34
    pad = 0.22
    for item in groups:
        item["field_lines"] = [
            textwrap.fill("− " + x, width=34) for x in item["fields"]
        ]
        item["method_lines"] = [
            textwrap.fill("+ " + x + "()", width=34) for x in item["methods"]
        ]
        item["field_rows"] = sum(max(1, x.count("\n") + 1) for x in item["field_lines"])
        item["method_rows"] = sum(max(1, x.count("\n") + 1) for x in item["method_lines"])
        item["height"] = (
            header_h + pad
            + max(1, item["field_rows"]) * line_h + pad
            + max(1, item["method_rows"]) * line_h + pad
        )

    # If there are no classes, display remaining components as simple cards.
    if not groups:
        groups = [{
            "name": name, "kind": graph.nodes[name].get("kind", "File"),
            "fields": [], "methods": [], "field_lines": [],
            "method_lines": [], "field_rows": 0, "method_rows": 0,
            "height": 1.5
        } for name in standalone]
        standalone = []

    col_gap = 1.8
    row_gap = 1.25
    centers = {}
    card_bounds = {}

    # For the common three-class case, put the central/model class at the
    # top and the two collaborating classes beneath it. This creates a clear
    # hierarchy instead of an arbitrary alphabetical grid.
    if len(groups) == 3:
        hub = groups[0]
        hub_top = 0.0
        hub_bottom = hub_top - hub["height"]
        centers[hub["name"]] = (0.0, (hub_top + hub_bottom) / 2)
        card_bounds[hub["name"]] = (-card_w / 2, hub_bottom, card_w / 2, hub_top)

        lower = groups[1:]
        lower_top = hub_bottom - row_gap
        lower_x = [-(card_w + col_gap) / 2, (card_w + col_gap) / 2]
        for item, cx in zip(lower, lower_x):
            bottom = lower_top - item["height"]
            centers[item["name"]] = (cx, (lower_top + bottom) / 2)
            card_bounds[item["name"]] = (cx - card_w / 2, bottom, cx + card_w / 2, lower_top)
        rows = [groups[:1], lower]
        row_heights = [hub["height"], max(item["height"] for item in lower)]
        row_tops = [hub_top, lower_top]
        cols = 2
    else:
        cols = 2 if len(groups) > 1 else 1
        x_centers = [
            (i - (cols - 1) / 2) * (card_w + col_gap)
            for i in range(cols)
        ]
        rows = [groups[i:i + cols] for i in range(0, len(groups), cols)]
        row_heights = [max(item["height"] for item in row) for row in rows]
        row_tops = []
        current_top = 0.0
        for h in row_heights:
            row_tops.append(current_top)
            current_top -= h + row_gap
        for idx, item in enumerate(groups):
            row, col = divmod(idx, cols)
            cx = x_centers[col]
            top = row_tops[row]
            bottom = top - item["height"]
            centers[item["name"]] = (cx, (top + bottom) / 2)
            card_bounds[item["name"]] = (cx - card_w / 2, bottom, cx + card_w / 2, top)

    # Standalone functions/files appear in a separate bottom row.
    if standalone:
        standalone_y = min(row_tops[i] - row_heights[i] for i in range(len(rows))) - 1.5
        for i, name in enumerate(standalone):
            centers[name] = ((i - (len(standalone) - 1) / 2) * 3.0, standalone_y)

    fig_w = max(10, cols * card_w + (cols - 1) * col_gap + 2.0)
    bottom_edge = min((b[1] for b in card_bounds.values()), default=-3)
    if standalone:
        bottom_edge = min(bottom_edge, standalone_y - 1.0)
    fig_h = max(5.5, abs(bottom_edge) * 0.72 + 2.5)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    ax.set_title(title, fontsize=16, fontweight="bold", color="#172554", pad=18)

    # Aggregate graph relationships into class-to-class links. The analyzers
    # often record creates/calls on member nodes (for example
    # StudentManagement.main -> Student), so map those back to their owner class.
    relationship_labels = {"inherits", "implements", "composes", "depends on", "creates", "calls"}
    class_names = {item["name"] for item in groups}

    def owning_class(node_name):
        text_name = str(node_name)
        matches = [name for name in class_names if text_name.startswith(name + ".")]
        return max(matches, key=len) if matches else None

    class_links = {}
    for u, v, data in graph.edges(data=True):
        label = str(data.get("label", "")).strip()
        if label not in relationship_labels:
            continue
        source_class = str(u) if str(u) in class_names else owning_class(u)
        target_class = str(v) if str(v) in class_names else owning_class(v)
        if not source_class or not target_class or source_class == target_class:
            continue
        # Member-level creates/calls become meaningful class-level links.
        key = (source_class, target_class)
        class_links.setdefault(key, set()).add(label)

    # Draw each relationship as its own connector. Anchor connectors at card
    # borders (not card centers), and place labels in the open space between
    # cards so they cannot be hidden beneath a UML card.
    relationship_order = (
        "inherits", "implements", "composes", "depends on", "creates", "calls"
    )
    for (source_class, target_class), labels in sorted(class_links.items()):
        sx, sy = centers[source_class]
        tx, ty = centers[target_class]
        s_left, s_bottom, s_right, s_top = card_bounds[source_class]
        t_left, t_bottom, t_right, t_top = card_bounds[target_class]

        # Choose the nearest facing sides and connect their border points.
        horizontal = abs(tx - sx) >= abs(ty - sy)
        if horizontal:
            if tx >= sx:
                start_point = (s_right, sy)
                end_point = (t_left, ty)
            else:
                start_point = (s_left, sy)
                end_point = (t_right, ty)
            label_x = (start_point[0] + end_point[0]) / 2
            base_label_y = (sy + ty) / 2 + 0.38
            label_offsets = [0.0, -0.48, 0.48]
        else:
            if ty >= sy:
                start_point = (sx, s_top)
                end_point = (tx, t_bottom)
            else:
                start_point = (sx, s_bottom)
                end_point = (tx, t_top)
            base_label_x = (sx + tx) / 2 + (0.62 if tx >= sx else -0.62)
            label_y = (start_point[1] + end_point[1]) / 2
            label_offsets = [0.0, 0.42, -0.42]

        ordered_labels = [label for label in relationship_order if label in labels]
        for index, label in enumerate(ordered_labels):
            # Separate multiple relationships instead of combining them into
            # one cramped label. Slightly curve parallel connectors apart.
            offset_index = index - (len(ordered_labels) - 1) / 2
            if horizontal:
                start = (start_point[0], start_point[1] + offset_index * 0.22)
                end = (end_point[0], end_point[1] + offset_index * 0.22)
                # Keep each label visibly above its own connector.
                label_y = base_label_y + offset_index * 0.62
                label_x_for_text = label_x
            else:
                start = (start_point[0] + offset_index * 0.22, start_point[1])
                end = (end_point[0] + offset_index * 0.22, end_point[1])
                label_x_for_text = base_label_x + offset_index * 0.95

            arrow_style = "-|>" if label in {"inherits", "implements"} else "->"
            arrow = FancyArrowPatch(
                start, end, arrowstyle=arrow_style, mutation_scale=13,
                linewidth=1.45, color="#526579",
                connectionstyle="arc3,rad=0.0",
                shrinkA=7, shrinkB=8, zorder=1
            )
            ax.add_patch(arrow)
            ax.text(
                label_x_for_text, label_y, label,
                ha="center", va="center", fontsize=7.2,
                fontweight="semibold", color="#334155",
                bbox=dict(facecolor="white", edgecolor="#cbd5e1",
                          linewidth=0.45, boxstyle="round,pad=0.18", alpha=0.98),
                zorder=6
            )

    # Draw each class as one UML card with separate attribute/operation rows.
    for item in groups:
        name = item["name"]
        left, bottom, right, top = card_bounds[name]
        header_color = "#d9c7f2" if item["kind"] == "Interface" else "#c7e6f2"
        ax.add_patch(FancyBboxPatch(
            (left, bottom), card_w, item["height"],
            boxstyle="round,pad=0.04,rounding_size=0.10",
            facecolor="white", edgecolor="#526579",
            linewidth=1.35, zorder=3
        ))
        ax.add_patch(Rectangle(
            (left, top - header_h), card_w, header_h,
            facecolor=header_color, edgecolor="#526579",
            linewidth=1.0, zorder=4
        ))
        ax.text((left + right) / 2, top - header_h / 2,
                ("«interface» " if item["kind"] == "Interface" else "") + name,
                ha="center", va="center", fontsize=10,
                fontweight="bold", color="#172554", zorder=5)

        y = top - header_h - pad
        field_text = "\n".join(item["field_lines"]) or " "
        field_height = max(1, item["field_rows"]) * line_h
        ax.text(left + 0.18, y - field_height / 2, field_text,
                ha="left", va="center", fontsize=8.2,
                color="#334155", linespacing=1.15, zorder=5)
        y -= field_height + pad
        divider_y = y + pad / 2
        ax.plot([left, right], [divider_y, divider_y],
                color="#94a3b8", linewidth=0.8, zorder=5)

        method_text = "\n".join(item["method_lines"]) or " "
        method_height = max(1, item["method_rows"]) * line_h
        ax.text(left + 0.18, y - method_height / 2, method_text,
                ha="left", va="center", fontsize=8.2,
                color="#334155", linespacing=1.15, zorder=5)

    for name in standalone:
        x, y = centers[name]
        ax.text(x, y, textwrap.fill(name, 24), ha="center", va="center",
                fontsize=8.5, color="#1f2937",
                bbox=dict(boxstyle="round,pad=0.5", facecolor="#d9e0e8",
                          edgecolor="#64748b", linewidth=1.1), zorder=5)

    if card_bounds:
        left_edge = min(b[0] for b in card_bounds.values()) - 1.0
        right_edge = max(b[2] for b in card_bounds.values()) + 1.0
        top_edge = max(b[3] for b in card_bounds.values()) + 1.0
        bottom_edge = min(b[1] for b in card_bounds.values()) - 1.0
    else:
        left_edge, right_edge, top_edge, bottom_edge = -5, 5, 3, -3
    if standalone:
        left_edge = min(left_edge, min(x for x, _ in centers.values()) - 2)
        right_edge = max(right_edge, max(x for x, _ in centers.values()) + 2)
        bottom_edge = min(bottom_edge, standalone_y - 1.0)

    ax.set_xlim(left_edge, right_edge)
    ax.set_ylim(bottom_edge, top_edge)
    ax.axis("off")
    fig.tight_layout(pad=1.2)

    image_buffer = BytesIO()
    fig.savefig(image_buffer, format="png", dpi=200,
                bbox_inches="tight", facecolor="white")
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
