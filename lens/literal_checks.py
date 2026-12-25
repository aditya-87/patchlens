"""Disprove narrowly specified errors on isolated literal assignments."""
import ast
import re


def _length(value):
    if isinstance(value, (ast.Tuple, ast.List)) and all(
            isinstance(item, ast.Constant) for item in value.elts):
        return len(value.elts)
    if isinstance(value, ast.Constant) and type(value.value) in (str, bytes):
        return len(value.value)
    return None


def _in_bounds(node):
    size = _length(node.value)
    index = node.slice
    sign = 1
    if isinstance(index, ast.UnaryOp) and isinstance(index.op, (ast.USub, ast.UAdd)):
        sign = -1 if isinstance(index.op, ast.USub) else 1
        index = index.operand
    return (size is not None and isinstance(index, ast.Constant)
            and type(index.value) is int and -size <= sign * index.value < size)


def _fits(target, value):
    size = _length(value)
    if size is None or not isinstance(target, (ast.Tuple, ast.List)):
        return False
    stars = 0
    for part in target.elts:
        if isinstance(part, ast.Starred):
            stars += 1
            part = part.value
        if not isinstance(part, ast.Name):
            return False
    if stars:
        return stars == 1 and size >= len(target.elts) - 1
    return size == len(target.elts)


def _decimal(tree, call):
    # Only a direct, unshadowed conversion. Avoid guessing about other module code.
    if (len(tree.body) != 1 or not isinstance(call.func, ast.Name)
            or call.func.id != "int" or call.keywords or len(call.args) != 1):
        return False
    arg = call.args[0]
    if not isinstance(arg, ast.Constant) or type(arg.value) is not str:
        return False
    return len(arg.value) <= 64 and bool(re.fullmatch(r"[+-]?[0-9](?:_?[0-9])*", arg.value.strip(" \t\r\n")))


def contradicted_error(tree, issue):
    """Filter only single-error claims. Leave unrelated diagnoses untouched."""
    line = issue.line
    matches = [s for s in tree.body if s.lineno <= line <= s.end_lineno]
    if len(matches) != 1:
        return None
    stmt = matches[0]
    if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
            or stmt.lineno != stmt.end_lineno):
        return None
    target, value = stmt.targets[0], stmt.value
    claim = issue.problem.strip().lower().rstrip(".")
    if claim in {"unpacking error", "too many values to unpack", "not enough values to unpack"}:
        if _fits(target, value):
            return "valid_unpack"
    if not isinstance(target, ast.Name):
        return None
    if isinstance(value, ast.Subscript) and re.fullmatch(
            r"(?:indexerror: )?(?:list |tuple |string )?index out of range", claim):
        if _in_bounds(value):
            return "valid_index"
    if isinstance(value, ast.Call) and _decimal(tree, value):
        if claim in {"invalid literal for int() with base 10: " + repr(value.args[0].value),
                     "invalid literal for int() with base 10"}:
            return "valid_decimal"
    return None
