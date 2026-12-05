"""Read this repo's own source so the chat answers about the real code."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".idea", ".vscode", "static", "downloads"}
CORE = ["app/main.py", "app/models.py", "app/database.py", "app/schemas.py"]
MAX_FILES = 8
MAX_CHARS_PER_FILE = 3500
MAX_TOTAL = 24000


SELF = Path(__file__).resolve()


def _iter_files():
    for path in ROOT.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.resolve() == SELF:
            continue
        yield path


def file_tree() -> str:
    rels = sorted(str(p.relative_to(ROOT)) for p in _iter_files())
    return "\n".join(rels)


def _score(path: Path, text: str, words) -> int:
    name = str(path.relative_to(ROOT)).lower()
    score = sum(3 for w in words if w in name)
    low = text.lower()
    score += sum(1 for w in words if w in low)
    return score


def build_codebase_block(question: str) -> str:
    words = re.findall(r"[a-zA-Z_]{3,}", (question or "").lower())
    files = list(_iter_files())
    if not files:
        return ""

    chosen = []
    for rel in CORE:
        p = ROOT / rel
        if p.exists():
            chosen.append(p)

    scored = []
    for p in files:
        if p in chosen:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        scored.append((_score(p, text, words), p))
    scored.sort(key=lambda item: -item[0])

    for score, p in scored:
        if score <= 0 or len(chosen) >= MAX_FILES:
            break
        chosen.append(p)

    parts = ["FILE TREE:\n" + file_tree()]
    total = 0
    for p in chosen:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        parts.append("FILE " + str(p.relative_to(ROOT)) + ":\n" + text[:MAX_CHARS_PER_FILE])
        total += len(text[:MAX_CHARS_PER_FILE])
        if total >= MAX_TOTAL:
            break

    return "PROJECT CODEBASE (the real files of this repo):\n\n" + "\n\n".join(parts)


IMPORT_RE = re.compile(r"^[ \t]*from[ \t]+(app[\w\.]*)[ \t]+import[ \t]+(.+)$", re.M)


def _module_path(dotted):
    rel = dotted.replace(".", "/")
    p = ROOT / (rel + ".py")
    if p.exists():
        return p
    p2 = ROOT / rel / "__init__.py"
    if p2.exists():
        return p2
    return None


def defined_names(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
    return names


def check_answer_imports(answer):
    problems = []
    for module, names in IMPORT_RE.findall(answer or ""):
        module = module.strip()
        path = _module_path(module)
        if path is None:
            problems.append(module + " does not exist in this repo")
            continue
        have = defined_names(path)
        missing = []
        flat = names.replace("(", " ").replace(")", " ").replace("\\", " ")
        for raw in flat.split(","):
            name = raw.strip().split(" as ")[0].strip()
            if name and name not in have:
                missing.append(name)
        if missing:
            problems.append(", ".join(missing) + " is missing from " + module)
    if not problems:
        return ""
    lines = ["---", "VERIFY (checked against your real files):"]
    lines.extend("- " + p for p in problems)
    lines.append("Add these before using this code.")
    return "\n".join(lines)
