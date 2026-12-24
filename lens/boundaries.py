"""Show the exact effect of changing an integer comparison without running either file."""
import ast
from collections import Counter
import operator

from .checks import number


# The workbench displays the values as JavaScript numbers. Leave room for both neighbors.
LIMIT = 2**53 - 2
OPERATORS = {ast.Gt: (">", operator.gt), ast.GtE: (">=", operator.ge),
             ast.Lt: ("<", operator.lt), ast.LtE: ("<=", operator.le)}


def _integer(node):
    value = number(node)
    if type(value) is int and abs(value) <= LIMIT:
        return value
    return None


def _comparisons(source):
    """Index unambiguous, single-return functions by everything except inclusivity."""
    nodes = ast.parse(source).body
    counts = Counter(node.name for node in nodes
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
    for fn in nodes:
        if not isinstance(fn, ast.FunctionDef) or fn.decorator_list or counts[fn.name] != 1:
            continue
        body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
        if len(body) != 1 or not isinstance(body[0], ast.Return):
            continue
        stmt = body[0]
        if stmt.lineno != stmt.end_lineno or stmt.lineno == fn.lineno:
            continue
        test = stmt.value
        yes, no = True, False
        if isinstance(test, ast.IfExp):
            yes, no = _integer(test.body), _integer(test.orelse)
            if yes is None or no is None or yes == no:
                continue
            test = test.test
        if not isinstance(test, ast.Compare) or len(test.ops) != 1 or type(test.ops[0]) not in OPERATORS:
            continue
        left, right = test.left, test.comparators[0]
        flipped = isinstance(right, ast.Name)
        param, cutoff = (right, _integer(left)) if flipped else (left, _integer(right))
        args = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
        if cutoff is None or not isinstance(param, ast.Name) or not any(a.arg == param.id for a in args):
            continue
        symbol, compare = OPERATORS[type(test.ops[0])]
        outcomes = []
        for value in (cutoff - 1, cutoff, cutoff + 1):
            take_first = compare(cutoff, value) if flipped else compare(value, cutoff)
            outcomes.append(yes if take_first else no)
        # Normalize just this operator on our private parse tree for structural matching.
        # A change to the signature, docstring, direction or either result stays unmatched.
        test.ops = [ast.Gt() if symbol.startswith(">") else ast.Lt()]
        yield ast.dump(fn), (stmt.lineno, param.id, cutoff, symbol, outcomes), fn


def boundary_changes(before, source, changed):
    """Report a change, leaving the intended result for a human to decide."""
    if not before or not changed or ("<" not in source and ">" not in source):
        return []
    notes = []
    try:
        original = {key: data for key, data, _ in _comparisons(before)}
        for key, (line, name, cutoff, symbol, outcomes), _ in _comparisons(source):
            if line not in changed or key not in original:
                continue
            _, _, _, previous, prior = original[key]
            if previous == symbol:
                continue
            rows = [{"input": cutoff + offset, "original": old, "updated": new}
                    for offset, (old, new) in enumerate(zip(prior, outcomes), start=-1)]
            notes.append({"line": line, "name": name, "from_op": previous, "to_op": symbol,
                          "rows": rows})
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        # A pasted original can be incomplete. Keep the ordinary updated-file review.
        return []
    return notes


def integer_probes(source):
    """Show actual integer examples when there is no original to compare.

    Only cover an entire function if the signature has no other logic to
    review. This also keeps a model from moving a claim onto the docstring.
    """
    notes = []
    if "<" not in source and ">" not in source:
        return notes
    try:
        for _, (line, name, cutoff, op, values), fn in _comparisons(source):
            args = fn.args
            params = args.posonlyargs + args.args + args.kwonlyargs
            if (len(params) != 1 or args.vararg or args.kwarg or args.defaults
                    or any(args.kw_defaults) or getattr(fn, "type_params", [])):
                continue
            annotations = (params[0].annotation, fn.returns)
            if any(a is not None and not isinstance(a, ast.Name) for a in annotations):
                continue
            if params[0].annotation and params[0].annotation.id != "int":
                continue
            rows = [{"input": cutoff + offset, "updated": value}
                    for offset, value in enumerate(values, start=-1)]
            notes.append({"start": fn.lineno, "line": line, "name": name, "to_op": op,
                          "rows": rows})
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return []
    return notes


def local_lines(report):
    """Changed comparisons cover one line. Single-file probes cover a simple function."""
    lines = {note["line"] for note in report.get("boundaries", ())}
    for note in report.get("probes", ()):
        lines.update(range(note["start"], note["line"] + 1))
    return lines
