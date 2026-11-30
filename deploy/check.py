"""Check submitted Python source without importing or executing it."""
import ast
import json
import sys

errors = []
for path, source in json.load(sys.stdin).items():
    if path.endswith(".py"):
        try:
            ast.parse(source, filename=path)
        except SyntaxError as exc:
            errors.append(dict(path=path, line=exc.lineno, message=exc.msg))
print(json.dumps(errors))
