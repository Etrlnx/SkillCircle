"""Rebuild index.json: every Python docstring and comment in the codebase, mapped to its file.

Each entry records the line, the kind (docstring/comment), the enclosing scope
(module, class or function) and the text, so the team, or an LLM, can see what
the code says it does without opening every file.

Run from the repo root:  python tools/build_index.py
"""
import ast
import io
import json
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", "node_modules", "out", ".venv", "venv"}


def scopes(tree):
    """(start, end, qualified name) for every class and function, outermost first."""
    found = []

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                found.append((child.lineno, child.end_lineno, name, child))
                walk(child, name)
            else:
                walk(child, prefix)

    walk(tree, "")
    return found


def index_python(path):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    spans = scopes(tree)
    entries = []

    doc = ast.get_docstring(tree)
    if doc:
        entries.append(dict(line=1, kind="docstring", scope="<module>", text=doc))
    for start, _, name, node in spans:
        doc = ast.get_docstring(node)
        if doc:
            entries.append(dict(line=start, kind="docstring", scope=name, text=doc))

    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            line = tok.start[0]
            inner = [s for s in spans if s[0] <= line <= s[1]]  # last match is innermost
            scope = inner[-1][2] if inner else "<module>"
            entries.append(dict(line=line, kind="comment", scope=scope, text=tok.string.lstrip("#").strip()))

    return sorted(entries, key=lambda e: e["line"])


def main():
    # ponytail: Python only, frontend JS/JSX comments are not indexed; add a scanner if that is needed
    files = {}
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if SKIP_DIRS & set(rel.parts):
            continue
        entries = index_python(path)
        if entries:
            files[rel.as_posix()] = entries
    out = dict(generated_by="tools/build_index.py", files=files)
    (ROOT / "index.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"index.json: {sum(map(len, files.values()))} entries from {len(files)} files")


if __name__ == "__main__":
    main()
