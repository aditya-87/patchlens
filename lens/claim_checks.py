"""Narrow checks for claims contradicted by a simple function's syntax."""
import ast
import re


def _name(node, text):
    return isinstance(node, ast.Name) and node.id == text


def _handled(fn, body, line, claim):
    # Require a direct conversion and an unconditional literal fallback.
    if len(body) != 1 or not isinstance(body[0], ast.Try):
        return False
    block = body[0]
    if (block.finalbody or block.orelse or len(block.handlers) != 1
            or len(block.body) != 1 or not isinstance(block.body[0], ast.Return)):
        return False
    handler = block.handlers[0]
    ret = block.body[0]
    call = ret.value
    if not (line == ret.lineno == ret.end_lineno and isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name) and call.func.id in {"int", "float"}
            and len(call.args) == 1 and isinstance(call.args[0], ast.Name)
            and not call.keywords and _name(handler.type, "ValueError")
            and not handler.name and len(handler.body) == 1
            and isinstance(handler.body[0], ast.Return)
            and isinstance(handler.body[0].value, ast.Constant)):
        return False
    names = {a.arg for a in fn.args.args}
    if call.args[0].id not in names or names & {call.func.id, "ValueError"}:
        return False
    return bool(re.search(r"\b(?:does not handle|fails to handle|does not catch|uncaught)\b", claim)
                and re.search(r"\bvalueerror\b", claim)
                and not re.search(r"\b(?:should|instead|typeerror|overflowerror|fallback|return)\b", claim))


def _first_branch(fn, first, line, claim):
    # A single integer comparison on a parameter has a satisfying input.
    if not isinstance(first, ast.If) or first.lineno != line:
        return False
    test = first.test
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq))
            and isinstance(test.left, ast.Name) and test.left.id in {a.arg for a in fn.args.args}
            and isinstance(test.comparators[0], ast.Constant)
            and type(test.comparators[0].value) is int
            and test.comparators[0].value.bit_length() <= 48
            and len(first.body) == 1 and isinstance(first.body[0], ast.Return)
            and isinstance(first.body[0].value, ast.Constant)):
        return False
    quoted = re.escape(ast.unparse(test).lower())
    return bool(re.match(rf"^(?:this condition|the condition `?{quoted}`?) will never be "
                         r"(?:true|met) (?:because the next condition|if the previous condition)\b", claim))


def _overwrite(fn, body, line, claim):
    # Limit this check to writes into a newly constructed or default dictionary.
    if re.search(r"\b(?:should|instead|overwrites?|resets?|shared|mutable|expected)\b", claim):
        return False
    if not re.match(r"^this (?:line|statement|assignment) increments (?:the |a )?(?:count|value)\b", claim):
        return False
    init = None if body[0].lineno == line else body[0]
    if init is not None and len(body) < 2:
        return False
    write = body[0] if init is None else body[1]
    if (not isinstance(write, ast.Assign) or line != write.lineno
            or line != write.end_lineno or len(write.targets) != 1
            or not isinstance(write.value, ast.Constant) or type(write.value.value) is not int):
        return False
    target = write.targets[0]
    if not (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
            and isinstance(target.slice, ast.Name)):
        return False
    name = target.value.id
    if init is None:
        for arg, default in zip(reversed(fn.args.args), reversed(fn.args.defaults)):
            if arg.arg == name:
                return ((isinstance(default, ast.Dict) and not default.keys)
                        or (isinstance(default, ast.Call) and _name(default.func, "dict")
                            and not default.args and not default.keywords))
        return False
    if isinstance(init, ast.If):
        test = init.test
        if not (isinstance(test, ast.Compare) and _name(test.left, name)
                and len(test.ops) == 1 and isinstance(test.ops[0], ast.Is)
                and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None
                and len(init.body) == 1 and not init.orelse):
            return False
        init = init.body[0]
    return (isinstance(init, ast.Assign) and len(init.targets) == 1 and _name(init.targets[0], name)
            and isinstance(init.value, ast.Dict) and not init.value.keys)


def contradicted_claim(tree, issue):
    """Skip ambiguous scopes and assume ordinary built-ins and dictionary semantics."""
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        return None
    fn = tree.body[0]
    args = fn.args
    if (fn.decorator_list or getattr(fn, "type_params", ()) or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or fn.name in {"int", "float", "ValueError", "dict"}
            or any(a.annotation for a in args.args)
            or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))):
        return None
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    if not body:
        return None
    claim = issue.problem.strip().lower()
    # A bare "integer division" label is misleading for true division.
    # Keep mixed operations and more detailed diagnoses for manual inspection.
    if (claim.rstrip(".") in {"integer division", "floor division"}
            and len(body) == 1 and isinstance(body[0], ast.Return)
            and body[0].lineno == issue.line == body[0].end_lineno
            and body[0].value is not None):
        expr = body[0].value
        nodes = list(ast.walk(expr))
        if (any(isinstance(n, ast.Div) for n in nodes)
                and all(isinstance(n, (ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
                                       ast.Name, ast.Constant, ast.Load, ast.UnaryOp, ast.USub, ast.UAdd))
                        for n in nodes)
                and all(n.id in {a.arg for a in args.args} for n in nodes if isinstance(n, ast.Name))
                and all(type(n.value) in (int, float) for n in nodes if isinstance(n, ast.Constant))):
            return "true_division"
    if _handled(fn, body, issue.line, claim):
        return "handled_value_error"
    if _first_branch(fn, body[0], issue.line, claim):
        return "first_branch"
    if _overwrite(fn, body, issue.line, claim):
        return "constant_write"
    return None
