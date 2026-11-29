"""Small, safe edits to model source code, used by one-click fixes.

We edit text (keeping the user's formatting and comments) at positions found with `ast`.
Every function returns new source; nothing here writes files.
"""

from __future__ import annotations

import ast


def _model_fn(tree: ast.Module) -> ast.FunctionDef | None:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "model":
            return node
    return None


def _body_calls(fn: ast.FunctionDef) -> list[ast.Call]:
    return [n for n in ast.walk(fn) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name) and n.func.id == "Body"]


def _kw(call: ast.Call, name: str):
    for k in call.keywords:
        if k.arg == name:
            return k
    return None


def body_vars(code: str) -> dict[str, str]:
    """Body name -> the variable holding its shape, from `Body(part, name="base")` calls in
    model(). Bodies whose shape isn't a plain variable are left out."""
    fn = _model_fn(ast.parse(code))
    out: dict[str, str] = {}
    if fn is None:
        return out
    for i, call in enumerate(_body_calls(fn)):
        if not call.args or not isinstance(call.args[0], ast.Name):
            continue
        k = _kw(call, "name")
        name = k.value.value if k and isinstance(k.value, ast.Constant) else "body"
        out[name] = call.args[0].id
    return out


def insert_before_return(code: str, lines: list[str]) -> str:
    """Insert lines just above model()'s final `return`, at its indentation."""
    if not lines:
        return code
    fn = _model_fn(ast.parse(code))
    if fn is None:
        raise ValueError("no model() function to edit")
    rets = [n for n in fn.body if isinstance(n, ast.Return)]
    if not rets:
        raise ValueError("model() has no top-level return to insert before")
    ret = rets[-1]
    src = code.splitlines(keepends=True)
    line = src[ret.lineno - 1]
    indent = line[: len(line) - len(line.lstrip())]
    block = "".join(f"{indent}{ln}\n" for ln in lines)
    return "".join(src[: ret.lineno - 1]) + block + "".join(src[ret.lineno - 1:])


def _fmt_rot(rot) -> str:
    return "(" + ", ".join(f"{v:g}" for v in rot) + ")"


def set_print_orientation(code: str, rot) -> str:
    """Set the module-level `print_orientation = (x, y, z)` (replace or add)."""
    tree = ast.parse(code)
    src = code.splitlines(keepends=True)
    new = (f"print_orientation = {_fmt_rot(rot)}  # how it lies on the bed "
           "(found by make_support_free)\n")
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "print_orientation" for t in node.targets):
            return "".join(src[: node.lineno - 1]) + new + "".join(src[node.end_lineno:])
    # after `params = ...` if present, else after the last import
    after = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            after = node.end_lineno
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "params" for t in node.targets):
            after = node.end_lineno
    return "".join(src[:after]) + "\n" + new + "".join(src[after:])


def set_print_orientations(code: str, groups: dict[str, tuple]) -> str:
    """Set entries of the module-level `print_orientations = {"piece": (x, y, z)}`
    (merged with what's there). Works however the model builds its bodies (loops too)."""
    tree = ast.parse(code)
    src = code.splitlines(keepends=True)
    current: dict[str, tuple] = {}
    existing = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "print_orientations" for t in node.targets):
            existing = node
            try:
                current = dict(ast.literal_eval(node.value))
            except ValueError:
                current = {}
    current.update(groups)
    body = ", ".join(f"{k!r}: {_fmt_rot(v)}" for k, v in current.items())
    new = (f"print_orientations = {{{body}}}  # how pieces lie on the bed "
           "(found by make_support_free)\n")
    if existing is not None:
        return "".join(src[: existing.lineno - 1]) + new + "".join(src[existing.end_lineno:])
    after = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            after = node.end_lineno
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "params" for t in node.targets):
            after = node.end_lineno
    return "".join(src[:after]) + "\n" + new + "".join(src[after:])


def set_body_orientation(code: str, groups: dict[str, tuple], body_groups: dict[str, str]) -> str:
    """Add/replace `orientation=(...)` on the Body(...) calls of the given groups.
    `body_groups` maps body name -> group name (as the scene reports them)."""
    fn = _model_fn(ast.parse(code))
    if fn is None:
        raise ValueError("no model() function to edit")
    lines = code.splitlines(keepends=True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln))

    def pos(lineno: int, col: int) -> int:
        return offs[lineno - 1] + len(lines[lineno - 1].encode()[:col].decode(errors="ignore"))

    edits: list[tuple[int, int, str]] = []
    for call in _body_calls(fn):
        k = _kw(call, "name")
        name = k.value.value if k and isinstance(k.value, ast.Constant) else None
        if name is None or body_groups.get(name) not in groups:
            continue
        rot = _fmt_rot(groups[body_groups[name]])
        ok = _kw(call, "orientation")
        if ok is not None:
            edits.append((pos(ok.value.lineno, ok.value.col_offset),
                          pos(ok.value.end_lineno, ok.value.end_col_offset), rot))
        else:
            end = pos(call.end_lineno, call.end_col_offset) - 1  # before ")"
            edits.append((end, end, f", orientation={rot}"))
    for a, b, text in sorted(edits, reverse=True):
        code = code[:a] + text + code[b:]
    return code
