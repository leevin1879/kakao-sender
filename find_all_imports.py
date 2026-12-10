import ast
import os
from pathlib import Path

imports = set()
for p in Path("_dev_source").glob("*.py"):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    imports.add(a.name.split('.')[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split('.')[0])
    except Exception as e:
        print(f"Error parsing {p}: {e}")

print("All modules imported by encrypted code:")
for m in sorted(imports):
    print("  -", m)
