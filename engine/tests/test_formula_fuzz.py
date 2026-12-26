"""The KPI formula language on ten thousand generated inputs (analysis/formula.py).

Text is made of the language's own pieces and of anything else, and trees are printed back as text. An input parses or
is refused with ``Invalid`` and a sentence; nothing else is raised, whatever was typed. The seed is fixed, so a run that
fails fails again and prints the input. No Hypothesis here: the language is small enough for ``random``.
"""

from __future__ import annotations

import math
import random
import time
import unittest
from typing import Any

from desk_engine.analysis.formula import FUNCS, Fn, Name, Num, Op, evaluate, parse
from desk_engine.errors import Invalid

SEED = 20261226
MONTHS = [f"m{i}" for i in range(6)]
PIECES = [*FUNCS, "revenue", "cash", "_x1", "__class__", "import", "eval", "0", "1", "3", "36", "37", "2.5", "91.25", "9" * 80,
          "+", "-", "*", "/", "(", ")", ",", " ", "\t", "−", "×", "÷", ".", "e5", "=", ";", "'", '"', "[", "]", "{", "}", "\\",
          "\n", "\0", "²", "٣", "ربح", "\U0001d7d9", "sum", "ABS(", "MAX(", "SUMN(", ", 3)"]
VALUES = {"revenue": [100.0, 0.0, -5.0, 1e200, 3.0, 7.5], "cash": [None, 1.0, 2.0, -3.0, 0.0, 9.0]}


def value(name: str, i: int) -> float | None:
    return VALUES.get(name, [1.0] * len(MONTHS))[i]


def tree(r: random.Random, depth: int) -> Any:
    kind = r.random()
    if depth == 0 or kind < 0.25:
        return Num(float(r.choice([0, 1, 2, 12, 0.5, 91.25]))) if r.random() < 0.4 else Name(r.choice(["revenue", "cash", "x"]))
    if kind < 0.65:
        return Op(r.choice("+-*/"), tree(r, depth - 1), tree(r, depth - 1))
    f = r.choice(list(FUNCS))
    if f in {"SUMN", "AVGN", "PREV"}:
        return Fn(f, (tree(r, depth - 1), Num(float(r.randint(1, 36)))))
    if f == "IFPOS" and r.random() < 0.5:
        return Fn(f, (tree(r, depth - 1), Num(float(r.randint(0, 9)))))
    least, most = FUNCS[f]
    return Fn(f, tuple(tree(r, depth - 1) for _ in range(r.randint(least, 4) if most is None else least)))


def text(node: Any) -> str:
    if isinstance(node, Num):
        return f"{node.v:g}"
    if isinstance(node, Name):
        return node.n
    if isinstance(node, Op):
        return f"({text(node.a)} {node.op} {text(node.b)})"
    return f"{node.f}({', '.join(text(a) for a in node.args)})"


class AnyInput(unittest.TestCase):
    def reads_or_refuses(self, typed: str) -> Any:
        """The tree, or None when the input was refused."""
        try:
            node = parse(typed)
        except Invalid as refused:
            self.assertRegex(str(refused), r"(?s)\w.*\.$", typed)
            return None
        got = evaluate(node, MONTHS, len(MONTHS) - 1, value)
        self.assertTrue(got is None or math.isfinite(got), typed)
        return node

    def test_generated_text(self) -> None:
        r = random.Random(SEED)
        read = 0
        for _ in range(7000):
            read += self.reads_or_refuses("".join(r.choice(PIECES) for _ in range(r.randint(0, 14)))) is not None
        self.assertGreater(read, 100)          # some of it has to be formulas, or the test looks at refusals only

    def test_a_formula_printed_from_its_tree_reads_back_as_the_same_tree(self) -> None:
        r = random.Random(SEED)
        done = 0
        while done < 3000:
            node = tree(r, r.randint(0, 5))
            typed = text(node)
            if len(typed) > 400:
                continue
            self.assertEqual(self.reads_or_refuses(typed), node, typed)
            done += 1

    def test_the_number_of_arguments_of_every_function(self) -> None:
        for f, (least, most) in FUNCS.items():
            for n in range(0, (most or least + 3) + 2):
                args = ["revenue"] + ["2"] * (n - 1) if n else []
                with self.subTest(f=f, arguments=n):
                    if least <= n and (most is None or n <= most):
                        self.assertEqual(len(parse(f"{f}({', '.join(args)})").args), n)
                    else:
                        self.assertRaises(Invalid, parse, f"{f}({', '.join(args)})")


class TooMuch(unittest.TestCase):
    def test_deep_and_long_input_is_refused(self) -> None:
        for typed in ("(" * 33 + "1" + ")" * 33, "ABS(" * 40 + "x" + ")" * 40, "(" * 400, "-" * 33 + "1", "-" * 399 + "1",
                      "1" + "+1" * 200, "x" * 401):
            with self.subTest(typed=typed[:12], length=len(typed)):
                self.assertRaises(Invalid, parse, typed)
        self.assertEqual(evaluate(parse("-" * 32 + "1"), MONTHS, 0, value), 1.0)

    def test_functions_inside_functions_take_no_longer_at_each_level(self) -> None:
        # twice the work at each level was hours for these thirty
        months = [str(i) for i in range(48)]
        nested = "SUMN(" * 30 + "x" + ", 2)" * 30
        started = time.monotonic()
        self.assertEqual(evaluate(parse(nested), months, 47, lambda n, i: 1.0), 2.0 ** 30)
        self.assertLess(time.monotonic() - started, 2)

    def test_a_result_too_large_for_a_figure_is_no_value(self) -> None:
        for typed in ("9" * 400, "9" * 200 + " * " + "9" * 190, "9" * 190 + "*" + "9" * 190 + " / 0.1"):
            with self.subTest(typed=typed[-12:]):
                self.assertIsNone(evaluate(parse(typed), MONTHS, 0, value))


if __name__ == "__main__":
    unittest.main()
