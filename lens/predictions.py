"""Cross-check simple model examples against a bounded subset of Python expressions."""
import ast
import math
import operator
import re

from .checks import COMPARISONS, bindings

# Only fully labeled, scalar examples. Do not infer intent from arbitrary prose.
_VALUE = r"(?:True|False|None|[+-]?[0-9]{1,16}(?:\.[0-9]{1,16})?)"
_PAIR = re.compile(
    rf"\bexpected(?: output| result)?(?:\s*[:=]\s*|\s+)({_VALUE})[,; #]+"
    rf"(?:actual|(?:different )?predicted|got)(?: output| result)?(?:\s*[:=]\s*|\s+)({_VALUE})\.?$", re.I
)
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}


def bounded(value):
    if type(value) is bool:
        return value
    if type(value) in (int, float) and abs(value) <= 10**15 and math.isfinite(value):
        return value
    raise ValueError


def literal(node):
    if isinstance(node, ast.Constant):
        return bounded(node.value)
    if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
            and isinstance(node.operand, ast.Constant)):
        value = bounded(node.operand.value)
        return -value if isinstance(node.op, ast.USub) else +value
    raise ValueError


def calculate(node, values, depth=0):
    if depth > 12:
        raise ValueError

    def part(child):
        return calculate(child, values, depth + 1)

    if isinstance(node, ast.Name):
        return values[node.id]
    if isinstance(node, ast.BinOp):
        return bounded(_OPS[type(node.op)](part(node.left), part(node.right)))
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        return COMPARISONS[type(node.ops[0])](part(node.left), part(node.comparators[0]))
    if isinstance(node, ast.IfExp):
        return part(node.body if part(node.test) else node.orelse)
    if isinstance(node, ast.BoolOp):
        for child in node.values:
            value = part(child)
            if bool(value) == isinstance(node.op, ast.Or):
                break
        return value
    return literal(node)


def branch_result(body, values, visited, depth=0):
    """Follow only a bounded path of if/elif/else and early returns."""
    if depth > 6 or len(body) > 12:
        raise ValueError
    for stmt in body:
        visited.add(stmt.lineno)
        if isinstance(stmt, ast.Return):
            return calculate(stmt.value, values)
        if not isinstance(stmt, ast.If):
            raise ValueError
        path = stmt.body if calculate(stmt.test, values) else stmt.orelse
        result = branch_result(path, values, visited, depth + 1)
        if result is not None:
            return result
    return None


class SkippedStatement(ValueError):
    """The given input bypasses the statement named by the model."""


def predict(tree, line, example):
    """Match simple returns and a concrete call or Input field."""
    functions = [fn for fn in tree.body if isinstance(fn, ast.FunctionDef)
                 and fn.lineno <= line <= fn.end_lineno]
    if len(functions) != 1:
        raise ValueError
    fn = functions[0]
    # Avoid credit for a named example if that name has another binding.
    if sum(fn.name in bindings(n) for n in ast.walk(tree)) != 1:
        raise ValueError
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    args = fn.args
    if (fn.decorator_list or not body or line < body[0].lineno
            or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))
            or args.posonlyargs or args.vararg or args.kwarg
            or args.kwonlyargs or args.defaults or not 1 <= len(args.args) <= 6):
        raise ValueError
    names = [arg.arg for arg in args.args]
    if len(set(names)) != len(names):
        raise ValueError
    if example.lower().startswith("input:"):
        example = fn.name + "(" + example[6:].strip() + ")"
    call = ast.parse(example, mode="eval").body
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
            or call.func.id != fn.name or len(call.args) + len(call.keywords) != len(names)):
        raise ValueError
    values = {key: literal(arg) for key, arg in zip(names, call.args)}
    for kw in call.keywords:
        if kw.arg not in names or kw.arg in values:
            raise ValueError
        values[kw.arg] = literal(kw.value)
    visited = set()
    result = branch_result(body, values, visited)
    if result is None:
        raise ValueError
    if line not in visited:
        # A continuation line cannot be attributed to a separate statement.
        if any(isinstance(n, (ast.If, ast.Return)) and n.lineno == line for n in ast.walk(fn)):
            raise SkippedStatement
        raise ValueError
    return result


def _label(text):
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    return literal(ast.parse(text, mode="eval").body)


def check_example(tree, line, text):
    """Return a limited consistency result. The expected behavior remains unverified."""
    match = _PAIR.search(text.strip())
    if not match:
        return None, None
    expected, claimed = match.groups()
    try:
        prefix = text.strip()[:match.start()].rstrip(" ,;#")
        # A displayed assertion may repeat the predicted scalar before the labels.
        if "==" in prefix:
            left, _, right = prefix.rpartition("==")
            if right.strip() in (expected, claimed):
                prefix = left.strip()
        actual = predict(tree, line, prefix)
        predicted = _label(claimed)
    except SkippedStatement:
        return "off_path", None
    except (ArithmeticError, KeyError, SyntaxError, ValueError, RecursionError):
        actual = None
    if actual is not None:
        if (type(actual) is bool) != (type(predicted) is bool) or actual != predicted:
            return "conflict", actual
    # Keep a contract-based lead separate from an uninformative example.
    if actual is not None:
        try:
            wanted = _label(expected)
        except (ValueError, SyntaxError):
            wanted = None
        if (type(wanted) is bool) == (type(actual) is bool) and wanted == actual:
            if any(isinstance(fn, ast.FunctionDef) and fn.lineno <= line <= fn.end_lineno
                   and ast.get_docstring(fn, clean=False) for fn in tree.body):
                return "no_difference", actual
            return "same_result", None
    if expected.lower() == claimed.lower():
        return "same_result", None
    return ("consistent" if actual is not None else None), actual
