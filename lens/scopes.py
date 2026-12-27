"""Locate missing names without executing code or assuming an order of calls."""
import ast
from collections import defaultdict

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
CALLABLES = (*FUNCTIONS, ast.Lambda)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
TYPE_PARAMETERS = tuple(getattr(ast, t) for t in ("TypeVar", "TypeVarTuple", "ParamSpec") if hasattr(ast, t))


def import_name(alias):
    return alias.asname or alias.name.partition(".")[0]


def bindings(node):
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        yield node.id
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            yield import_name(alias)
    elif isinstance(node, (*FUNCTIONS, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
        yield node.name
    elif isinstance(node, ast.MatchMapping) and node.rest:
        yield node.rest
    elif isinstance(node, TYPE_PARAMETERS):
        yield node.name


def enum_exports(tree):
    """Recognize direct imports of the standard decorator that exports enum members."""
    decorators = set()
    modules = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "enum" and not stmt.level:
            decorators.update(import_name(a) for a in stmt.names if a.name == "global_enum")
        elif isinstance(stmt, ast.Import):
            modules.update(import_name(a) for a in stmt.names if a.name == "enum")

    def exports(dec):
        if isinstance(dec, ast.Name):
            return dec.id in decorators
        return (isinstance(dec, ast.Attribute) and dec.attr == "global_enum"
                and isinstance(dec.value, ast.Name) and dec.value.id in modules)

    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or not any(map(exports, cls.decorator_list)):
            continue
        for item in cls.body:
            if isinstance(item, (ast.Assign, ast.AnnAssign)):
                targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                for target in targets:
                    if isinstance(target, ast.Name) and not target.id.startswith("_"):
                        yield target.id


def missing_names(tree, nodes, builtins):
    """Resolve loads after collecting bindings. nodes must be in parent-first order."""
    owner = {tree: tree}
    visible_parent = {tree: None}
    names = defaultdict(set)
    names[tree].update(enum_exports(tree))
    loads = []
    global_names = defaultdict(set)
    # Type parameters have annotation scopes that vary across Python versions.
    uncertain = set()
    for node in nodes:
        scope = owner[node]
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loads.append(node)
        elif isinstance(node, ast.Global) and scope is not tree:
            global_names[scope].update(node.names)
        elif isinstance(node, TYPE_PARAMETERS):
            uncertain.add(node.name)

        if not isinstance(node, ast.arg):
            names[scope].update(bindings(node))
        for child in ast.iter_child_nodes(node):
            owner[child] = scope

        if isinstance(node, (*CALLABLES, ast.ClassDef, *COMPREHENSIONS)):
            # A method or comprehension cannot close over the class namespace.
            visible_parent[node] = visible_parent[scope] if isinstance(scope, ast.ClassDef) else scope
            if isinstance(node, COMPREHENSIONS):
                for child in ast.iter_child_nodes(node):
                    owner[child] = node
            else:
                if isinstance(node, ast.Lambda):
                    owner[node.body] = node
                else:
                    for stmt in node.body:
                        owner[stmt] = node
                if isinstance(node, CALLABLES):
                    # Defaults, annotations and decorators stay outside the body.
                    for arg in ast.iter_child_nodes(node.args):
                        if isinstance(arg, ast.arg):
                            names[node].add(arg.arg)
        elif isinstance(node, ast.comprehension):
            # The first iterable alone is evaluated by the surrounding scope.
            if node is scope.generators[0]:
                owner[node.iter] = owner[scope]
        elif isinstance(node, ast.NamedExpr):
            destination = scope
            while isinstance(destination, COMPREHENSIONS):
                destination = owner[destination]
            owner[node.target] = destination

    for scope, declared in global_names.items():
        names[tree].update(names[scope] & declared)
    for node in loads:
        if node.id in builtins or node.id in uncertain:
            continue
        scope = owner[node]
        while scope is not None:
            if node.id in names[scope]:
                break
            scope = tree if node.id in global_names.get(scope, ()) else visible_parent[scope]
        else:
            yield node
