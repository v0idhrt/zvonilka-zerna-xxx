#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import sys
import tomllib

BACKEND_DIR = Path(__file__).resolve().parent.parent
POLICY_PATH = BACKEND_DIR / "architecture.toml"

FORBIDDEN_DOMAIN_ROOTS = {
    "fastapi",
    "httpx",
    "smtplib",
    "pyrofork",
    "pyrogram",
    "dotenv",
    "uvicorn",
}
FORBIDDEN_LEGACY_IMPORTS = {
    "app.storage",
    "app.config",
    "app.services",
    "app.routers",
    "app.models",
    "app.seeds",
}


def load_policy() -> dict:
    return tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))


def is_legacy_exempt(rel_posix: str, policy: dict) -> bool:
    prefixes = policy.get("migration", {}).get("legacy_exempt_prefixes", [])
    return any(rel_posix == p or rel_posix.startswith(p) for p in prefixes)


def module_name_for(path: Path) -> str:
    rel = path.relative_to(BACKEND_DIR).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def resolve_relative(current_mod: str, is_pkg_init: bool, level: int, mod: str | None) -> str:
    parts = current_mod.split(".")
    base = parts if is_pkg_init else parts[:-1]
    up = max(0, level - 1)
    anchor = base[: len(base) - up] if up <= len(base) else []
    if mod:
        anchor.extend(mod.split("."))
    return ".".join(anchor)


def extract_public_all(public_file: Path) -> set[str] | None:
    if not public_file.exists():
        return None
    tree = ast.parse(public_file.read_text(encoding="utf-8"), filename=str(public_file))
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.target is not None:
            targets, value = [node.target], node.value
        for tgt in targets:
            if isinstance(tgt, ast.Name) and tgt.id == "__all__" and isinstance(value, (ast.List, ast.Tuple)):
                return {elt.value for elt in value.elts if isinstance(elt, ast.Constant) and isinstance(elt.value, str)}
    return None


def owner_of_app_file(rel_parts: tuple[str, ...]) -> str | None:
    if len(rel_parts) >= 2 and rel_parts[0] == "app":
        if rel_parts[1] == "kernel":
            return "kernel"
        if rel_parts[1] == "bootstrap":
            return "bootstrap"
        if rel_parts[1] == "modules" and len(rel_parts) >= 3:
            return rel_parts[2]
    return None


def check_slice_anatomy(slice_dir: Path, policy: dict, errors: list[str]) -> None:
    sname = slice_dir.name
    layers: dict[str, int] = policy["layers"]
    if sname not in layers:
        errors.append(f"ARCH006 {slice_dir.relative_to(BACKEND_DIR)}: slice '{sname}' not registered in architecture.toml [layers]")
    for req in ("__init__.py", "SLICE.md", "contracts.py", "public.py"):
        p = slice_dir / req
        if not p.exists():
            errors.append(f"ARCH006 app/modules/{sname}: missing required file '{req}'")
    public_py = slice_dir / "public.py"
    if public_py.exists() and extract_public_all(public_py) is None:
        errors.append(f"ARCH006 app/modules/{sname}/public.py: must define explicit top-level __all__ = [...]")


def _iter_module_level_nodes(stmts: list[ast.stmt]) -> list[ast.AST]:
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(stmts)
    while stack:
        cur = stack.pop()
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        out.append(cur)
        stack.extend(ast.iter_child_nodes(cur))
    return out


def check_python_file(
    path: Path,
    policy: dict,
    slice_edges: dict[str, set[str]],
    errors: list[str],
) -> None:
    rel = path.relative_to(BACKEND_DIR)
    rel_posix = rel.as_posix()
    if is_legacy_exempt(rel_posix, policy):
        return

    limits = policy["limits"]
    layers: dict[str, int] = policy["layers"]
    same_allowed: dict[str, list[str]] = policy.get("same_layer_allowed", {})
    json_owners: dict[str, str] = policy.get("json_owners", {})
    banned_names = set(limits.get("banned_filenames", []))

    if path.name in banned_names:
        errors.append(f"ARCH006 {rel_posix}:1 banned catch-all filename '{path.name}' — use a specific capability name")

    src = path.read_text(encoding="utf-8")
    line_count = len(src.splitlines())
    is_test = rel.parts[0] == "tests"
    if path.name == "__init__.py" and rel.parts[0] == "app":
        max_lines = limits["max_init_file_lines"]
    elif path.name == "router.py":
        max_lines = limits["max_router_file_lines"]
    elif is_test:
        max_lines = limits["max_test_file_lines"]
    else:
        max_lines = limits["max_app_file_lines"]

    if line_count > max_lines:
        errors.append(f"ARCH005 {rel_posix}:1 file has {line_count} lines (limit {max_lines})")

    tree = ast.parse(src, filename=rel_posix)
    if is_test:
        return

    owner = owner_of_app_file(rel.parts)
    is_domain_file = len(rel.parts) >= 4 and rel.parts[:2] == ("app", "modules") and rel.parts[3] == "domain"
    cur_mod = module_name_for(path)
    is_pkg_init = path.name == "__init__.py"

    # Top-level mutable lock checks in app/modules
    if owner not in (None, "kernel", "bootstrap"):
        for sub in _iter_module_level_nodes(tree.body):
            if isinstance(sub, ast.Call):
                call_txt = ast.unparse(sub.func)
                if call_txt in {"asyncio.Lock", "threading.Lock", "threading.RLock", "Lock", "RLock"}:
                    errors.append(f"ARCH004 {rel_posix}:{sub.lineno} forbidden module-level lock '{call_txt}()' — store on service/container instance")

    for node in ast.walk(tree):
        # Function size check
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and owner is not None:
            span = (node.end_lineno or node.lineno) - node.lineno + 1
            if span > limits["max_function_lines"]:
                errors.append(f"ARCH005 {rel_posix}:{node.lineno} function '{node.name}' is {span} lines (limit {limits['max_function_lines']})")

        # Global & dynamic import & lock hygiene in modules
        if owner not in (None, "kernel", "bootstrap"):
            if isinstance(node, ast.Global):
                errors.append(f"ARCH004 {rel_posix}:{node.lineno} forbidden 'global' statement in module '{owner}'")
            if isinstance(node, ast.Call) and ast.unparse(node.func) in {"__import__", "importlib.import_module"}:
                errors.append(f"ARCH002 {rel_posix}:{node.lineno} dynamic import forbidden inside app/modules")
            if isinstance(node, ast.With):
                ctx_txt = " ".join(ast.unparse(item.context_expr).lower() for item in node.items)
                if "lock" in ctx_txt:
                    for body_stmt in node.body:
                        for inner in ast.walk(body_stmt):
                            if isinstance(inner, ast.Await):
                                errors.append(f"ARCH004 {rel_posix}:{inner.lineno} forbidden 'await' inside synchronous lock block")

        # JSON ownership check
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in json_owners:
            expected_owner = json_owners[node.value]
            if owner != expected_owner and owner != "bootstrap":
                errors.append(f"ARCH006 {rel_posix}:{node.lineno} JSON '{node.value}' is exclusively owned by '{expected_owner}', not '{owner}'")

        # Import boundary checks
        imported_targets: list[tuple[str, list[str], int]] = []
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_targets.append((alias.name, [], node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if any(a.name == "*" for a in node.names):
                errors.append(f"ARCH002 {rel_posix}:{node.lineno} wildcard 'import *' is forbidden")
                continue
            target_mod = (
                resolve_relative(cur_mod, is_pkg_init, node.level, node.module)
                if node.level > 0
                else (node.module or "")
            )
            imported_targets.append((target_mod, [a.name for a in node.names], node.lineno))

        for target_mod, names, lineno in imported_targets:
            if not target_mod:
                continue
            root_pkg = target_mod.split(".")[0]
            if is_domain_file:
                if root_pkg in FORBIDDEN_DOMAIN_ROOTS or target_mod.startswith("app.bootstrap"):
                    errors.append(f"ARCH003 {rel_posix}:{lineno} pure domain/ cannot import '{target_mod}'")
                if any(seg in {"repo", "refusals_repo", "router", "client", "channels"} for seg in target_mod.split(".")):
                    errors.append(f"ARCH003 {rel_posix}:{lineno} pure domain/ cannot import IO/persistence module '{target_mod}'")

            if owner in (None, "bootstrap"):
                continue

            if any(target_mod == leg or target_mod.startswith(f"{leg}.") for leg in FORBIDDEN_LEGACY_IMPORTS):
                errors.append(f"ARCH001 {rel_posix}:{lineno} new code cannot import legacy module '{target_mod}'")
                continue

            if owner == "kernel":
                if target_mod.startswith(("app.modules", "app.bootstrap")):
                    errors.append(f"ARCH001 {rel_posix}:{lineno} L0 kernel cannot import upward '{target_mod}'")
                continue

            # owner is a slice in app/modules/<owner>
            if target_mod.startswith("app.bootstrap"):
                errors.append(f"ARCH001 {rel_posix}:{lineno} module '{owner}' cannot import app.bootstrap")
                continue

            tparts = target_mod.split(".")
            if len(tparts) >= 3 and tparts[:2] == ["app", "modules"]:
                dst = tparts[2]
                if dst == owner:
                    continue
                slice_edges.setdefault(owner, set()).add(dst)
                # ARCH002: must import only app.modules.<dst>.public or .contracts
                if target_mod not in {f"app.modules.{dst}.public", f"app.modules.{dst}.contracts"}:
                    errors.append(
                        f"ARCH002 {rel_posix}:{lineno} forbidden deep import '{target_mod}' "
                        f"(allowed: app.modules.{dst}.public or app.modules.{dst}.contracts)"
                    )
                elif target_mod.endswith(".public") and names:
                    pub_all = extract_public_all(BACKEND_DIR / "app" / "modules" / dst / "public.py")
                    if pub_all is not None:
                        for sym in names:
                            if sym not in pub_all:
                                errors.append(f"ARCH002 {rel_posix}:{lineno} '{sym}' is not exported in app.modules.{dst}.public.__all__")

                # ARCH001: layer check
                src_layer = layers.get(owner, -1)
                dst_layer = layers.get(dst, 999)
                allowed_peers = same_allowed.get(owner, [])
                if not (dst_layer < src_layer or (dst_layer == src_layer and dst in allowed_peers)):
                    errors.append(
                        f"ARCH001 {rel_posix}:{lineno} layer violation: {owner}(L{src_layer}) -> {dst}(L{dst_layer})"
                    )


def run_checks(target_slice: str | None = None) -> list[str]:
    policy = load_policy()
    errors: list[str] = []
    slice_edges: dict[str, set[str]] = {}

    if target_slice:
        sdir = BACKEND_DIR / "app" / "modules" / target_slice
        if not sdir.exists():
            return [f"ARCH006 app/modules/{target_slice}: slice directory does not exist"]
        check_slice_anatomy(sdir, policy, errors)
        for py in sorted(sdir.rglob("*.py")):
            check_python_file(py, policy, slice_edges, errors)
        tdir = BACKEND_DIR / "tests" / "modules" / target_slice
        if tdir.exists():
            for py in sorted(tdir.rglob("*.py")):
                check_python_file(py, policy, slice_edges, errors)
        return errors

    modules_root = BACKEND_DIR / "app" / "modules"
    if modules_root.exists():
        for child in sorted(modules_root.iterdir()):
            if child.is_dir() and not child.name.startswith("__"):
                check_slice_anatomy(child, policy, errors)

    for folder in ("app", "tests"):
        root = BACKEND_DIR / folder
        if root.exists():
            for py in sorted(root.rglob("*.py")):
                if "__pycache__" not in py.parts:
                    check_python_file(py, policy, slice_edges, errors)

    sorter = TopologicalSorter(slice_edges)
    try:
        list(sorter.static_order())
    except CycleError as exc:
        errors.append(f"ARCH001 slice dependency cycle detected: {exc.args[1]}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Agent-First backend architectural rules.")
    parser.add_argument("--slice", help="Check only a single module slice (parallel-worker safe).")
    args = parser.parse_args(argv)

    violations = run_checks(target_slice=args.slice)
    if violations:
        for v in violations:
            print(f"[FAIL] {v}", file=sys.stderr)
        print(f"\nFound {len(violations)} architectural rule violation(s).", file=sys.stderr)
        return 1
    scope = f"slice '{args.slice}'" if args.slice else "entire backend"
    print(f"[OK] Architecture rules verified for {scope} (0 violations).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
