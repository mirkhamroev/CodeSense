import ast


def chunks(files):
    for path, source in files.items():
        lines = source.splitlines()
        symbols = {1: ""}
        imports = []
        if path.endswith(".py"):
            try:
                tree = ast.parse(source)
            except (SyntaxError, ValueError):
                tree = None

            def visit(node, parent=""):
                for child in ast.iter_child_nodes(node):
                    name = parent
                    if isinstance(child, (ast.Import, ast.ImportFrom)):
                        imports.append(ast.unparse(child))
                    if isinstance(
                        child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        name = ".".join(filter(None, (parent, child.name)))
                        symbols[child.lineno] = name
                        symbols.setdefault(child.end_lineno + 1, parent)
                    visit(child, name)

            if tree:
                visit(tree)
        boundaries = sorted(set(symbols) | {len(lines) + 1})
        for first, last in zip(boundaries, boundaries[1:]):
            for start in range(first, last, 80):
                end = min(last, start + 80)
                yield {
                    "path": path,
                    "line": start,
                    "end_line": end - 1,
                    "symbol": symbols[first],
                    "imports": imports[:48],
                    "text": "\n".join(lines[start - 1 : end - 1])[:8000],
                }
