"""Show small, reproducible disagreements between documentation and a return expression."""
import ast
from collections import Counter
import re

from .predictions import calculate, literal


def _examples(fn, doc, args, expr):
    """Prefer explicit examples. Do not interpret arbitrary prose or run doctest."""
    if '>>>' in doc:
        lines = doc.splitlines()
        for prompt, output in zip(lines, lines[1:]):
            if not prompt.strip().startswith(">>> "):
                continue
            text = prompt.strip()[4:].strip()
            if (len(text) > 150 or len(output) > 48 or "#" in text or "#" in output
                    or not text.isprintable() or not output.strip().isprintable()):
                continue
            try:
                call = ast.parse(text, mode="eval").body
                if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
                        or call.func.id != fn.name or call.keywords or len(call.args) != len(args)):
                    continue
                inputs = [literal(n) for n in call.args]
                wanted = literal(ast.parse(output.strip(), mode="eval").body)
            except (SyntaxError, ValueError, RecursionError, OverflowError):
                continue
            yield inputs, wanted, "The docstring includes this example."
        return

    # Accept only complete short statements. Never infer a contract from a name.
    if len(args) == 2 and re.fullmatch(
            r"return the (?:midpoint|mean|arithmetic mean|average) of two numbers\.?", doc, re.I):
        for a, b in ((2, 6), (3, 8)):
            reason = "The mean of two numbers is their sum divided by two."
            if (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add)
                    and any(isinstance(x, ast.BinOp) and isinstance(x.op, ast.Div)
                            for x in (expr.left, expr.right))):
                reason += " Here division happens before addition."
            yield [a, b], (a + b) / 2, reason
    if len(args) != 1:
        return
    threshold = re.fullmatch(
        r"(?:pass at|return true (?:at|for)) (-?[0-9]{1,12}) (and above|or more|and below|or less)\.?",
        doc, re.I)
    if threshold and isinstance(expr, ast.Compare):
        yield [int(threshold[1])], True, "The documented threshold includes equality."
    fee = re.fullmatch(
        r"(?:delivery|shipping) is free for orders of ([0-9]{1,12}) or more\. "
        r"otherwise the fee is [0-9]{1,12}\.?", doc, re.I)
    if fee and isinstance(expr, ast.IfExp):
        yield [int(fee[1])], 0, "The documented free delivery threshold includes equality."


def disagreements(source, changed):
    """At most one advisory per changed return. Never award rule or AI credit."""
    if not changed or not ('"' in source or "'" in source):
        return []
    tree = ast.parse(source)
    counts = Counter(n.name for n in tree.body
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
    notes = []
    for fn in tree.body:
        if (not isinstance(fn, ast.FunctionDef) or fn.decorator_list
                or counts[fn.name] != 1 or getattr(fn, 'type_params', ())
                or len(fn.body) != 2 or not isinstance(fn.body[1], ast.Return)):
            continue
        doc = ast.get_docstring(fn, clean=False)
        stmt = fn.body[1]
        args = fn.args
        if (not doc or len(doc) > 1200 or stmt.lineno != stmt.end_lineno
                or stmt.lineno not in changed or args.vararg or args.kwarg or args.kwonlyargs
                or args.defaults or args.posonlyargs or not 1 <= len(args.args) <= 6):
            continue
        names = [a.arg for a in args.args]
        if len(set(names)) != len(names) or any(
                a.annotation and (not isinstance(a.annotation, ast.Name)
                                  or a.annotation.id not in {"int", "float", "bool"}) for a in args.args):
            continue
        expr = stmt.value
        if not expr or any(isinstance(n, (ast.Call, ast.Yield, ast.YieldFrom, ast.NamedExpr,
                                           ast.Attribute, ast.Subscript)) for n in ast.walk(expr)):
            continue
        for inputs, expected, reason in _examples(fn, doc.strip(), names, expr):
            if any(a.annotation and a.annotation.id != type(x).__name__
                   and not (a.annotation.id == "float" and type(x) is int)
                   for a, x in zip(args.args, inputs)):
                continue
            try:
                actual = calculate(expr, dict(zip(names, inputs)))
            except (ArithmeticError, ValueError, KeyError, RecursionError):
                continue
            if (type(expected) is bool) == (type(actual) is bool) and actual == expected:
                continue
            notes.append(dict(line=stmt.lineno, call=fn.name + "(" + ", ".join(map(repr, inputs)) + ")",
                              expected=repr(expected), calculated=repr(actual), reason=reason))
            break
    return notes
