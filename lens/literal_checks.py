"""Classify supported literal operations without running submitted code."""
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
    if size is None or not isinstance(index, ast.Constant) or type(index.value) is not int:
        return None
    return -size <= sign * index.value < size


def _fits(target, value):
    size = _length(value)
    if size is None or not isinstance(target, (ast.Tuple, ast.List)):
        return None
    stars = 0
    for part in target.elts:
        if isinstance(part, ast.Starred):
            stars += 1
            part = part.value
        if not isinstance(part, ast.Name):
            return None
    if stars > 1:
        return None
    if stars:
        return size >= len(target.elts) - 1
    return size == len(target.elts)


def _decimal(tree, call):
    # Only a direct, unshadowed conversion. Avoid guessing about other module code.
    if (len(tree.body) != 1 or not isinstance(call.func, ast.Name)
            or call.func.id != "int" or call.keywords or len(call.args) != 1):
        return None
    arg = call.args[0]
    if not isinstance(arg, ast.Constant) or type(arg.value) is not str:
        return None
    if len(arg.value) > 64 or not arg.value.isascii():
        return None
    return bool(re.fullmatch(r"[+-]?[0-9](?:_?[0-9])*", arg.value.strip(" \t\r\n\v\f")))


def assignment(tree, line):
    matches = [s for s in tree.body if s.lineno <= line <= s.end_lineno]
    if len(matches) != 1:
        return None
    stmt = matches[0]
    if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
            or stmt.lineno != stmt.end_lineno):
        return None
    return stmt


def check_literal(tree, issue):
    """Return (rejection reason, local exception note) for an isolated operation."""
    stmt = assignment(tree, issue.line)
    if stmt is None:
        return None, None
    target, value = stmt.targets[0], stmt.value
    claim = issue.problem.strip().lower().rstrip(".")
    if isinstance(target, (ast.List, ast.Tuple)):
        fits = _fits(target, value)
        if fits is False:
            return None, "ValueError because the sequence length cannot satisfy the unpacking targets"
        if fits and re.fullmatch(
                r"(?:valueerror: )?(?:unpacking error|(?:too many|not enough) values to unpack)"
                r"(?: \(expected (?:at least )?[0-9]+(?:, got [0-9]+)?\))?", claim):
            return "valid_unpack", None
    if not isinstance(target, ast.Name):
        return None, None
    if isinstance(value, ast.Subscript):
        fits = _in_bounds(value)
        if fits is False:
            return None, "IndexError because the index is outside the literal sequence"
        if fits and re.fullmatch(r"(?:indexerror: )?(?:list |tuple |string )?index out of range", claim):
            return "valid_index", None
    if isinstance(value, ast.Call):
        valid = _decimal(tree, value)
        if valid is False:
            return None, "ValueError because the string is invalid for the built-in base-10 int conversion"
        if valid and claim in {"invalid literal for int() with base 10: " + repr(value.args[0].value),
                               "invalid literal for int() with base 10"}:
            return "valid_decimal", None
    return None, None
