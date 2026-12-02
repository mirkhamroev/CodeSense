"""Run fixed Python checks against a disposable copy of the submitted head."""

import ast
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

files = json.load(sys.stdin)
errors = []
lint = []
print_calls = []
with tempfile.TemporaryDirectory(dir="/tmp") as workspace:
    root = Path(workspace)
    for path, source in files.items():
        relative = Path(path)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("Invalid snapshot path")
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
        if path.endswith(".py"):
            try:
                tree = ast.parse(source, filename=path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ExceptHandler) and node.type is None:
                        lint.append(
                            dict(
                                path=path,
                                line=node.lineno,
                                message="Bare except also intercepts process-control exceptions.",
                                severity="medium",
                                rule="E722",
                            )
                        )
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "print"
                    ):
                        print_calls.append(dict(path=path, line=node.lineno))

            except SyntaxError as exc:
                errors.append(dict(path=path, line=exc.lineno, message=exc.msg))
    log = ""
    status = "skipped"
    django = "manage.py" in files and "django.core.management" in files["manage.py"]
    if not errors and (django or any(Path(p).match("test*.py") for p in files)):
        with tempfile.TemporaryFile(dir="/tmp") as output:
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        "import os,sys,unittest; sys.path.insert(0,os.getcwd()); "
                        "import runpy; runpy.run_path('manage.py',run_name='__main__')" if django else
                        "import os,sys,unittest; sys.path.insert(0,os.getcwd()); "
                        "suite=unittest.defaultTestLoader.discover(sys.argv[1]); "
                        "result=unittest.TextTestRunner().run(suite); "
                        "missing_deps = result.errors and not result.failures and "
                        "all(isinstance(test, unittest.loader._FailedTest) and "
                        "'ModuleNotFoundError: No module named' in trace for test,trace in result.errors); "
                        "sys.exit(6 if missing_deps else 1 if not result.wasSuccessful() else 0 if result.testsRun else 5)",
                        *(["test", "--noinput"] if django else ["tests" if (root / "tests").is_dir() else "."]),
                    ],
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=100 if django else 8,
                    env={"PATH": os.defpath, "HOME": workspace},
                )
                status = {0: "passed", 5: "skipped", 6: "blocked"}.get(result.returncode, "failed")
            except subprocess.TimeoutExpired:
                status = "timeout"
            output.seek(0)
            log = (
                output.read(8000).decode(errors="replace").replace(workspace + "/", "")
            )
            if django and status == "failed" and re.search(r"ModuleNotFoundError: No module named", log):
                status = "blocked"
print(
    json.dumps(
        {
            "lint_findings": lint,
            "print_calls": print_calls,
            "syntax_findings": errors,
            "tests": {"status": status, "log": log},
        }
    )
)
