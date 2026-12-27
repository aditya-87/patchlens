"""Check lexical visibility, simple function aliases and saved list mutations."""
import json
from pathlib import Path
from unittest import TestCase

from lens.changes import review
from lens.rules import inspect_source


def hits(source, code="PL114", *, names=True):
    return [f.line for f in inspect_source(source, check_names=names) if f.code == code]


class ScopeTests(TestCase):
    def test_siblings_do_not_share_parameters_or_imports(self):
        src = "def a(n):\n    import math\n    return math.sqrt(n)\ndef b(): return math.sqrt(n)"
        self.assertEqual(hits(src), [4, 4])
        self.assertEqual(hits(src, names=False), [])
        self.assertEqual(hits("from package import *\n" + src), [])

    def test_nested_closure_and_late_module_binding(self):
        src = ("def make(v):\n    def read(): return v + offset\n    return read\n"
               "offset = 2\nprint(read())")
        self.assertEqual(hits(src), [5])

    def test_nested_classes_skip_class_variables(self):
        src = ("class Box:\n    value = 3\n    label = str(value)\n"
               "    def get(self, default=value): return self.value + default\n"
               "    def wrong(self): return value\n    class Nested: other = value")
        self.assertEqual(hits(src), [5, 6])

    def test_class_in_function_captures_outer_parameter(self):
        self.assertFalse(hits("def build(k):\n    class C:\n        def read(self): return k\n    return C"))

    def test_defaults_decorators_and_annotations_use_outer_scope(self):
        self.assertEqual(hits("@wrap\ndef f(wrap, value: value, k=k): return value"), [1, 2, 2])
        self.assertEqual(hits("f = lambda x=x: x\nprint(x)"), [1, 2])

    def test_comprehension_first_iterable_is_outside(self):
        self.assertEqual(hits("items = [item for item in item]\nprint(item)"), [1, 2])
        self.assertFalse(hits("items = [[1]]\nprint({n: row for row in items for n in row if n})"))
        self.assertEqual(hits("class A:\n    xs = [1]\n    ys = [xs for i in xs]"), [3])

    def test_assignment_expression_escapes_comprehension(self):
        src = "def f(xs):\n    seen = [(v := x) for x in xs]\n    return seen, v\nprint(v)"
        self.assertEqual(hits(src), [4])

    def test_globals_and_nonlocals(self):
        self.assertFalse(hits("def init():\n    global rate\n    rate = 7\ninit()\nprint(rate)"))
        self.assertEqual(hits("global missing\nprint(missing)"), [2])
        self.assertFalse(hits("def f(x):\n    def inc():\n        nonlocal x\n        x += 1\n    return x"))

    def test_capture_and_handler_names_are_local(self):
        self.assertEqual(hits("def f(x):\n    match x:\n        case [n]: print(n)\nprint(n)"), [4])
        self.assertEqual(hits("def f():\n    try: pass\n    except OSError as err: print(err)\nprint(err)"), [4])

    def test_enum_members_can_be_exported(self):
        for prefix in ("from enum import global_enum as export, Enum\n@export\nclass Day(Enum):",
                       "import enum as e\n@e.global_enum\nclass Day(e.Enum):"):
            self.assertEqual(hits(prefix+"\n    FIRST = 1\nprint(FIRST, SECOND)"), [5])

    def test_only_edited_lines_in_report(self):
        old = "def build(v): return v\nprint(v)\nprint(1)"
        result = review(old[:-2]+"v)", old, check_names=True)
        self.assertEqual(result["filtered"], 1)
        self.assertEqual([(f["line"], f["code"]) for f in result["findings"]], [(3, "PL114")])


class AliasTests(TestCase):
    def test_chain_and_keyword_only(self):
        src = "def order(q, *, unit): return q, unit\na = order\nb = a\nb(3)\nb(3, unit='kg')"
        self.assertEqual(hits(src, "PL112"), [4])

    def test_reassigned_or_shadowed_alias(self):
        prefix = "def f(x): return x\na = f\n"
        for tail in ("a = list\na()", "def g(a): return a()", "from m import *\na()", "a(*args)"):
            self.assertFalse(hits(prefix + tail, "PL112"))

    def test_ambiguous_target_and_early_call(self):
        for src in ("@wrap\ndef f(x): return x\na = f\na()", "def f(x): return x\na()\na = f",
                    "def f(x): return x\na = f\nf = list\na()", "a = f\ndef f(x): return x\na()"):
            self.assertFalse(hits(src, "PL112"))

    def test_direct_and_alias_calls_use_same_binding_rules(self):
        prefix = "def f(x, /, y=3): return x+y\nrun = f\n"
        self.assertEqual(hits(prefix + "f(x=1)\nrun(x=1)\nrun(1)", "PL112"), [3, 4])


class ListTests(TestCase):
    def test_mutators_and_values(self):
        for method in ("append(3)", "insert(0, 3)", "extend([3])", "clear()", "remove(1)", "reverse()"):
            src = "def edit(xs: list): return xs." + method
            self.assertEqual(hits(src, "PL120"), [1])
        for method in ("pop()", "count(1)", "index(1)", "copy()", "append()", "append(*args)", "clear(1)"):
            self.assertFalse(hits("result = [1]." + method, "PL120"))

    def test_unknown_receiver_and_reassignment(self):
        for src in ("def f(xs): return xs.append(5)", "x = custom()\ny = x.clear()",
                    "def f(xs: list):\n    xs = other()\n    return xs.extend([1])"):
            self.assertFalse(hits(src, "PL120"))

    def test_multiline_return_location(self):
        src = "def f(xs: list):\n    return xs.append(\n        1\n    )"
        report = review(src, changed={3})
        self.assertEqual([(f["line"], f["code"]) for f in report["findings"]], [(3, "PL120")])


class CoverageCases(TestCase):
    def test_expected_lines_and_codes(self):
        rows = json.loads(Path("examples/coverage_diffs.json").read_text(encoding="utf-8"))
        self.assertEqual(len({case["id"] for case in rows}), 44)
        self.assertEqual(sum(not case["expected"] for case in rows), 22)
        for case in rows:
            with self.subTest(case=case["id"]):
                report = review(case["source"], case["before"], check_names=True)
                self.assertEqual([[f["line"], f["code"]] for f in report["findings"]], case["expected"])
