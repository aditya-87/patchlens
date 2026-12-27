"""Bounded static checks. No imports from the submitted file and no evaluation."""
import ast
import builtins
import inspect
import math
import operator
from collections import Counter
from dataclasses import dataclass

from .catalog import RULES
from .scopes import FUNCTIONS, bindings, import_name, missing_names


@dataclass(frozen=True, order=True)
class Finding:
    line: int
    code: str
    severity: str
    title: str
    fix: str
    end: int


SCOPES = (*FUNCTIONS, ast.Lambda, ast.ClassDef)
SEQUENCES = (ast.Tuple, ast.List)
LIST_MUTATORS = {"reverse": 0, "clear": 0, "append": 1, "extend": 1, "remove": 1, "insert": 2}
DIVISION = (ast.Div, ast.FloorDiv, ast.Mod)
# Evaluate only the empty case of a numeric length comparison.
COMPARISONS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
               ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
EXITS = (ast.Return, ast.Raise, ast.Continue, ast.Break)
BUILTINS = set(vars(builtins)) | {
    "__file__", "__cached__", "__path__", "__class__", "__annotations__", "__builtins__",
}


def number(node, depth=0):
    """Fold small numeric constants only. No powers, shifts, calls or sequence repetition."""
    if depth > 8:
        return None
    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) is int and value.bit_length() <= 64:
            return value
        if type(value) is float and math.isfinite(value):
            return value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        n = number(node.operand, depth + 1)
        if n is not None:
            return -n if isinstance(node.op, ast.USub) else n
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        left, right = number(node.left, depth + 1), number(node.right, depth + 1)
        if left is not None and right is not None:
            if isinstance(node.op, ast.Add):
                value = left + right
            elif isinstance(node.op, ast.Sub):
                value = left - right
            else:
                value = left * right
            if type(value) is int and value.bit_length() <= 64:
                return value
            if type(value) is float and math.isfinite(value):
                return value
    return None


def size(node):
    if isinstance(node, SEQUENCES) and not any(isinstance(e, ast.Starred) for e in node.elts):
        return len(node.elts)
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return len(node.value)
    return None


def kind(node):
    if isinstance(node, ast.Constant):
        return type(node.value)
    if isinstance(node, ast.JoinedStr):
        return str
    if isinstance(node, ast.List):
        return list
    if isinstance(node, ast.Tuple):
        return tuple
    if isinstance(node, ast.Dict):
        return dict
    if isinstance(node, ast.Set):
        return set
    n = number(node)
    if n is not None:
        return type(n)
    return None


def accepts_addition(left, right):
    numeric = (int, float, bool, complex)
    return (left in numeric and right in numeric) or (left == right and left in (str, bytes, list, tuple))


def signature(fn):
    """Model a plain local definition with inert placeholders, including positional-only args."""
    param = inspect.Parameter
    args = fn.args
    values = []
    positional = args.posonlyargs + args.args
    required = len(positional) - len(args.defaults)
    for i, arg in enumerate(positional):
        mode = param.POSITIONAL_ONLY if i < len(args.posonlyargs) else param.POSITIONAL_OR_KEYWORD
        values.append(param(arg.arg, mode, default=param.empty if i < required else None))
    if args.vararg:
        values.append(param(args.vararg.arg, param.VAR_POSITIONAL))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        values.append(param(arg.arg, param.KEYWORD_ONLY, default=param.empty if default is None else None))
    if args.kwarg:
        values.append(param(args.kwarg.arg, param.VAR_KEYWORD))
    return inspect.Signature(values)


def stops(stmt):
    if isinstance(stmt, EXITS):
        return True
    if isinstance(stmt, ast.If):
        return bool(stmt.orelse and any(map(stops, stmt.body)) and any(map(stops, stmt.orelse)))
    return False


def has_value_return(fn):
    todo = list(fn.body)
    found = False
    while todo:
        part = todo.pop()
        if isinstance(part, SCOPES):
            continue
        if isinstance(part, (ast.Yield, ast.YieldFrom)):
            return False
        if isinstance(part, ast.Return) and part.value is not None:
            if not (isinstance(part.value, ast.Constant) and part.value.value is None):
                found = True
        todo.extend(ast.iter_child_nodes(part))
    return found


def immediate(root):
    # A deferred lambda or generator body might never run in this statement.
    pending = [root]
    while pending:
        node = pending.pop()
        if isinstance(node, (*SCOPES, ast.GeneratorExp)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def assignment(stmt):
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value:
        return stmt.target.id, stmt.value
    return None, None


class Checks:
    """Analyse one syntax tree. Resolve only short, local chains of evidence."""

    def __init__(self, tree, *, check_names, package):
        self.tree = tree
        self.nodes = list(ast.walk(tree))
        self.parents = {child: n for n in self.nodes for child in ast.iter_child_nodes(n)}
        self.bound = Counter(name for n in self.nodes for name in bindings(n))
        self.check_names = check_names and "*" not in self.bound
        self.package = package
        self.signatures = {}
        self.alias_lines = {}
        self.issues = []
        self.loop_lines = set()
        self.body_bindings = {}
        self.custom_sort = {cls.name for cls in tree.body if isinstance(cls, ast.ClassDef)
                            and any(isinstance(m, FUNCTIONS) and m.name == "sort" for m in cls.body)}
        self.previous = {}
        for stmt in tree.body:
            if isinstance(stmt, FUNCTIONS) and not stmt.decorator_list and self.bound[stmt.name] == 1:
                try:
                    self.signatures[stmt.name] = signature(stmt)
                except ValueError:
                    # ast.parse accepts some invalid definitions, e.g. duplicate parameters.
                    continue
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)) and "*" not in self.bound:
                # Copy a known signature once per assignment, even for chains of aliases.
                name, value = assignment(stmt)
                if (name and self.bound[name] == 1 and isinstance(value, ast.Name)
                        and value.id in self.signatures):
                    self.signatures[name] = self.signatures[value.id]
                    self.alias_lines[name] = stmt.end_lineno
        for node in self.nodes:
            for _, rows in ast.iter_fields(node):
                if isinstance(rows, list) and rows and isinstance(rows[0], ast.stmt):
                    for prev, curr in zip(rows, rows[1:]):
                        self.previous[curr] = prev

    def add(self, node, code, detail="", *, header=False):
        rule = RULES[code]
        title = rule.title + (" (" + detail + ")" if detail else "")
        end = node.lineno if header else node.end_lineno or node.lineno
        self.issues.append(Finding(node.lineno, code, rule.severity, title, rule.fix, end))

    def builtin(self, node, names):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in names and not self.bound[node.func.id] and "*" not in self.bound)

    def statement(self, node):
        while node and not isinstance(node, (ast.stmt, ast.Lambda, ast.comprehension)):
            node = self.parents.get(node)
        return node

    def prior(self, node):
        # Stop at the previous statement. Do not propagate through calls or branches.
        if isinstance(node, ast.Name):
            name, rhs = assignment(self.previous.get(self.statement(node)))
            if node.id == name and self.bound[name] == 1:
                return rhs
        return node

    def length_arg(self, node):
        if self.builtin(node, {"len"}) and len(node.args) == 1 and not node.keywords:
            return node.args[0]
        return None

    def truth_implies_nonempty(self, test, seq, count, truth):
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self.truth_implies_nonempty(test.operand, seq, count, not truth)
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And if truth else ast.Or):
            return any(self.truth_implies_nonempty(n, seq, count, truth) for n in test.values)
        if isinstance(test, ast.Name) and test.id in (seq, count):
            return truth
        arg = self.length_arg(test)
        if isinstance(arg, ast.Name) and arg.id == seq:
            return truth
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            left, right, op = test.left, test.comparators[0], test.ops[0]
            compare = COMPARISONS.get(type(op))
            if compare:
                # If length zero can take this path, the guard is insufficient.
                for length, other in ((left, right), (right, left)):
                    arg = self.length_arg(length)
                    direct = isinstance(arg, ast.Name) and arg.id == seq
                    alias = isinstance(length, ast.Name) and length.id == count
                    value = number(other)
                    if (direct or alias) and value is not None:
                        empty = compare(0, value) if length is left else compare(value, 0)
                        return empty != truth
            if isinstance(left, ast.Name) and left.id == seq and size(right) == 0:
                return isinstance(op, ast.NotEq if truth else ast.Eq)
        return False

    @staticmethod
    def may_shrink(stmt, name):
        if not isinstance(stmt, (ast.Delete, ast.Expr, ast.Assign, ast.AnnAssign, ast.AugAssign)):
            return False
        for item in immediate(stmt):
            if isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute):
                receiver = item.func.value
                if (isinstance(receiver, ast.Name) and receiver.id == name
                        and item.func.attr in {"clear", "pop", "popitem", "remove", "discard"}):
                    return True
            if (isinstance(item, ast.Subscript) and isinstance(item.value, ast.Name)
                    and item.value.id == name and (isinstance(item.ctx, ast.Del)
                    or isinstance(item.ctx, ast.Store) and isinstance(item.slice, ast.Slice))):
                return True
        return False

    def guarded(self, node, seq, count):
        def proves(test, truth=True):
            return self.truth_implies_nonempty(test, seq, count, truth)

        child = node
        while child in self.parents:
            parent = self.parents[child]
            if isinstance(parent, ast.BoolOp):
                for operand in parent.values:
                    if operand is child:
                        break
                    if proves(operand, isinstance(parent.op, ast.And)):
                        return True
            if isinstance(child, ast.stmt):
                prior = self.previous.get(child)
                for _ in range(12):
                    if prior is None:
                        break
                    if isinstance(prior, ast.Assert) and proves(prior.test):
                        return True
                    if isinstance(prior, ast.If) and not prior.orelse and any(map(stops, prior.body)):
                        if proves(prior.test, False):
                            return True
                    name, rhs = assignment(prior)
                    if name == seq:
                        return (size(rhs) or 0) > 0
                    # A destructive operation between the guard and the division
                    # invalidates even a guard on the enclosing if or while.
                    if self.may_shrink(prior, seq):
                        return False
                    if isinstance(prior, ast.Expr) and isinstance(prior.value, ast.Call):
                        break
                    prior = self.previous.get(prior)
            if isinstance(parent, (ast.If, ast.IfExp, ast.While)):
                body = parent.body if isinstance(parent.body, list) else [parent.body]
                other = parent.orelse if isinstance(parent.orelse, list) else [parent.orelse]
                if (child in body and proves(parent.test)) or (child in other and proves(parent.test, False)):
                    return True
            if isinstance(parent, SCOPES):
                break
            child = parent
        return False

    def arithmetic(self, node):
        left, right = self.prior(node.left), self.prior(node.right)
        if isinstance(node.op, ast.Add):
            a, b = kind(left), kind(right)
            if a and b and not accepts_addition(a, b):
                self.add(node, "PL107", f"{a.__name__} + {b.__name__}")
        if not isinstance(node.op, DIVISION):
            return
        if isinstance(node.op, ast.Mod) and kind(left) in (str, bytes):
            return  # Formatting uses the same token.
        arg = self.length_arg(right)
        if number(right) == 0 or size(arg) == 0:
            self.add(node, "PL103")
        elif isinstance(arg, ast.Name):
            count = node.right.id if isinstance(node.right, ast.Name) else None
            if not self.guarded(node, arg.id, count):
                self.add(node, "PL105", "len(" + arg.id[:40] + ")")

    def call(self, node):
        if not isinstance(node.func, ast.Name):
            return
        if self.builtin(node, {"range"}) and len(node.args) == 3 and number(node.args[2]) == 0:
            self.add(node.args[2], "PL111")
        if self.builtin(node, {"int"}) and len(node.args) == 1 and not node.keywords:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and len(arg.value) <= 200:
                try:
                    int(arg.value, 10)
                except ValueError:
                    self.add(arg, "PL117")
        sig = self.signatures.get(node.func.id)
        if node.lineno <= self.alias_lines.get(node.func.id, 0):
            return
        if sig and not any(isinstance(a, ast.Starred) for a in node.args) and all(k.arg for k in node.keywords):
            try:
                sig.bind(*([None] * len(node.args)), **{k.arg: None for k in node.keywords})
            except TypeError as exc:
                self.add(node, "PL112", f"{node.func.id[:40]} · {str(exc)[:120]}")

    def names(self):
        used = set()
        if self.check_names:
            for node in missing_names(self.tree, self.nodes, BUILTINS):
                self.add(node, "PL114", node.id[:40])
        for node in self.nodes:
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                used.add(node.id)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Respect __all__ and simple string annotations conservatively.
                used.update(node.value.replace(".", " ").split())
        if self.package:
            return
        for node in self.tree.body:
            if not isinstance(node, (ast.ImportFrom, ast.Import)) or getattr(node, "module", "") == "__future__":
                continue
            for alias in node.names:
                name = import_name(alias)
                if name not in used and name not in {"*", "_"} and alias.name != alias.asname:
                    self.add(alias, "PL113", name[:40])

    def check(self, node):
        if isinstance(node, ast.stmt) and node in self.previous and stops(self.previous[node]):
            self.add(node, "PL109", header=True)
        if isinstance(node, (*FUNCTIONS, ast.Lambda)):
            for value in node.args.defaults + node.args.kw_defaults:
                if isinstance(value, (ast.Dict, ast.List, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)) or (
                    self.builtin(value, {"list", "dict", "set", "bytearray"})
                ):
                    self.add(value, "PL101")
            if isinstance(node, FUNCTIONS) and node.body and isinstance(node.body[-1], ast.If):
                if not any(map(stops, node.body)) and has_value_return(node):
                    self.add(node, "PL115", header=True)
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            self.add(node, "PL102", header=True)
        elif isinstance(node, ast.BinOp):
            self.arithmetic(node)
        elif isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            for left, op, right in zip(operands, node.ops, operands[1:]):
                if isinstance(op, (ast.Eq, ast.NotEq)) and any(
                        isinstance(x, ast.Constant) and x.value is None for x in (left, right)):
                    self.add(node, "PL104")
                    break
                if isinstance(op, (ast.Is, ast.IsNot)) and any(
                        isinstance(x, ast.Constant) and type(x.value) in (str, bytes, int, float, complex)
                        for x in (left, right)):
                    self.add(node, "PL116")
                    break
        elif isinstance(node, ast.Subscript):
            length = size(self.prior(node.value))
            index = number(node.slice)
            if length is not None and type(index) is int and not -length <= index < length:
                self.add(node, "PL106", f"index {index}, length {length}")
            if isinstance(node.slice, ast.Slice) and number(node.slice.step) == 0:
                self.add(node.slice, "PL111")
        elif isinstance(node, ast.Dict):
            seen = set()
            for key in node.keys:
                value = key.value if isinstance(key, ast.Constant) else number(key)
                if value is None and not isinstance(key, ast.Constant):
                    continue
                if value in seen:
                    self.add(key, "PL108")
                seen.add(value)
        elif isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
            test = node.test
            if isinstance(test, ast.Tuple) and size(test):
                self.add(test, "PL110")
            elif isinstance(test, ast.BoolOp):
                for value in test.values:
                    if isinstance(value, ast.Constant) and bool(value.value) == isinstance(test.op, ast.Or):
                        self.add(value, "PL110")
                        break
        elif isinstance(node, ast.Call):
            self.call(node)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self.loop_changes(node)
        elif isinstance(node, ast.Raise):
            error = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            if (isinstance(error, ast.Name) and error.id == "NotImplemented"
                    and not self.bound[error.id] and "*" not in self.bound):
                self.add(node, "PL121")
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.Return)):
            self.saved_in_place(node)
        if isinstance(node, ast.Assign):
            length = size(node.value)
            for target in node.targets:
                if length is None or not isinstance(target, SEQUENCES):
                    continue
                starred = sum(isinstance(e, ast.Starred) for e in target.elts)
                needed = len(target.elts) - starred
                if length < needed or (not starred and length != needed):
                    self.add(target, "PL118", f"{length} values for {needed} required targets")

    def loop_changes(self, loop):
        """Report size changes to the looped name unless the loop is left right after."""
        if not isinstance(loop.iter, ast.Name):
            return
        name = loop.iter.id

        def is_name(node):
            return isinstance(node, ast.Name) and node.id == name

        def changes(stmt):
            if isinstance(stmt, ast.Delete):
                return any(isinstance(t, ast.Subscript) and is_name(t.value)
                           and not isinstance(t.slice, ast.Slice) for t in stmt.targets)
            if not isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign, ast.AugAssign)):
                return False
            return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                       and n.func.attr in ("remove", "insert", "pop", "clear") and is_name(n.func.value)
                       for n in immediate(stmt))

        def scan(block, leaves, break_leaves=True, continue_leaves=False):
            # Walk backwards. A continue can bypass a later break. An if must
            # leave on both paths before it can suppress a preceding mutation.
            for stmt in reversed(block):
                if isinstance(stmt, SCOPES):
                    continue
                if isinstance(stmt, EXITS):
                    if isinstance(stmt, ast.Break):
                        leaves = break_leaves
                    elif isinstance(stmt, ast.Continue):
                        leaves = continue_leaves
                    else:
                        leaves = True
                    continue
                if isinstance(stmt, ast.If):
                    yes = scan(stmt.body, leaves, break_leaves, continue_leaves)
                    no = scan(stmt.orelse, leaves, break_leaves, continue_leaves)
                    leaves = yes and no
                    continue
                if not leaves and stmt.lineno not in self.loop_lines and changes(stmt):
                    self.add(stmt, "PL119", name[:40])
                    self.loop_lines.add(stmt.lineno)
                if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                    # Inner breaks resume after the inner loop. An inner continue
                    # may also reach its else suite before the outer loop resumes.
                    normal = scan(stmt.orelse, leaves, break_leaves, continue_leaves)
                    scan(stmt.body, normal and leaves, leaves, normal and leaves)
                    leaves = normal and leaves
                    continue
                parts = [getattr(stmt, f, []) for f in ("body", "orelse", "finalbody")]
                parts += [p.body for p in getattr(stmt, "handlers", []) + getattr(stmt, "cases", [])]
                for part in parts:
                    if part:
                        scan(part, leaves, break_leaves, continue_leaves)
            return leaves

        # The loop target itself can also bind the name to a different object.
        if not any(is_name(n) and isinstance(n.ctx, ast.Store)
                   for s in [loop.target, *loop.body] for n in immediate(s)):
            scan(loop.body, False)

    def list_receiver(self, receiver):
        value = self.prior(receiver)
        if kind(value) is list or self.builtin(value, {"list"}):
            return True
        # Respect an explicit list or list[T] parameter only with no rebinding.
        if not isinstance(receiver, ast.Name) or self.bound["list"] or "*" in self.bound:
            return False
        scope = self.parents.get(receiver)
        while scope and not isinstance(scope, SCOPES):
            scope = self.parents.get(scope)
        if isinstance(scope, FUNCTIONS):
            if scope not in self.body_bindings:
                self.body_bindings[scope] = {
                    name for stmt in scope.body for node in ast.walk(stmt) for name in bindings(node)
                }
            if receiver.id in self.body_bindings[scope]:
                return False
            args = scope.args
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                if arg.arg == receiver.id:
                    annotation = arg.annotation
                    if isinstance(annotation, ast.Subscript):
                        annotation = annotation.value
                    return isinstance(annotation, ast.Name) and annotation.id == "list"
        return False

    def saved_in_place(self, node):
        call = node.value
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
            return
        method = call.func.attr
        # Other libraries have sort and reverse methods that do return a value.
        if method == "sort" and not call.args and all(k.arg in ("key", "reverse") for k in call.keywords):
            receiver = self.prior(call.func.value)
            if (isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Name)
                    and receiver.func.id in self.custom_sort):
                return
            self.add(call, "PL120", "sort")
        elif (not call.keywords and LIST_MUTATORS.get(method) == len(call.args)
              and not any(isinstance(arg, ast.Starred) for arg in call.args)
              and self.list_receiver(call.func.value)):
            self.add(call, "PL120", method)

    def run(self):
        self.names()
        for node in self.nodes:
            self.check(node)
        return sorted(self.issues)
