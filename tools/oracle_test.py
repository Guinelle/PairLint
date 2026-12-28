"""Black-box differential tests. Run with Python 3.10+ and the native PairLint path.

All inputs are synthetic. The reference keeps a chronological list and scans
every earlier valid row, deliberately avoiding the checker's lookup indexes.
"""

import argparse
import json
import random
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import NamedTuple


SEED = 20261228
RANDOM_CASES = 24
SPACE = " \t\r\n"
FIELDS = ("prompt", "chosen", "rejected")
DUP = "DUPLICATE_PAIR"
CROSS = "CROSS_SPLIT_PAIR"
REVERSE = "REVERSED_PAIR"
SHARED = "SHARED_PROMPT"
PRIORITY = (DUP, CROSS, REVERSE, SHARED)


class Row(NamedTuple):
    split: str
    line: int
    prompt: str
    chosen: str
    rejected: str


def reject_constant(text):
    # Python accepts NaN and Infinity by default, but they are not JSON.
    raise ValueError(text)


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate object key")
    return obj


def parse_row(split, number, text):
    try:
        obj = json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_keys)
    except ValueError:
        return "INVALID_JSON"
    if not isinstance(obj, dict) or not all(isinstance(obj.get(k), str) for k in FIELDS):
        return "INVALID_RECORD"
    row = Row(split, number, *(obj[k] for k in FIELDS))
    if any(not value.strip(SPACE) for value in row[2:]):
        return "EMPTY_FIELD"
    if row.chosen == row.rejected:
        return "IDENTICAL_ANSWERS"
    return row


def relation(old, new):
    if old.prompt != new.prompt:
        return None
    if old.chosen == new.chosen and old.rejected == new.rejected:
        return DUP if old.split == new.split else CROSS
    if old.chosen == new.rejected and old.rejected == new.chosen:
        return REVERSE
    return SHARED if old.split != new.split else None


def reference(train, evaluation=None, limit=1000):
    history, issues = [], []
    summary = {"train_rows": 0, "eval_rows": 0, "errors": 0, "warnings": 0}
    for split, raw in (("train", train), ("eval", evaluation or "")):
        for line, text in enumerate(raw.removeprefix("\ufeff").split("\n"), 1):
            if not text.strip(SPACE):
                continue
            summary[split + "_rows"] += 1
            current = parse_row(split, line, text)
            related = None
            if isinstance(current, str):
                severity, code = "error", current
            else:
                # min() breaks equal-priority ties by first occurrence.
                candidates = [(c, old) for old in history if (c := relation(old, current))]
                history.append(current)
                if not candidates:
                    continue
                code, old = min(candidates, key=lambda item: PRIORITY.index(item[0]))
                severity = "warning"
                related = {"split": old.split, "line": old.line}
            summary[severity + "s"] += 1
            issues.append(dict(code=code, severity=severity, split=split, line=line,
                               related=related))
    summary.update(valid_rows=len(history), truncated=len(issues) > limit)
    counts = Counter(item["code"] for item in issues)
    return {"schema_version": 1, "summary": summary, "issues": issues[:limit],
            "counts": dict(counts)}


def row(p="p", a="A", b="B", **extra):
    return json.dumps(dict(prompt=p, chosen=a, rejected=b, **extra), ensure_ascii=False)


def lines(*records):
    return "\n".join(records)


def examples():
    """Each fixture also pins the expected codes independently of the oracle."""
    x, y, z = row(), row("p", "B", "A"), row("p", "A", "C")
    broken = "INVALID_JSON"
    invalid = "INVALID_RECORD"
    empty = "EMPTY_FIELD"
    equal = "IDENTICAL_ANSWERS"
    yield "clean", x, None, []
    yield "optional_metadata", row(id=17, tags=[None, True], meta={"c": 3}), None, []
    yield "blanks_and_crlf", lines("  ", "\r", x + "\r", "\t", x, ""), None, [DUP]
    yield "bom_per_file", "\ufeff" + x, "\ufeff" + y, [REVERSE]
    yield "bom_after_line_one", lines(x, "\ufeff" + x), None, [broken]
    yield "malformed", lines("{", "[1,]", x + " garbage", "NaN"), None, [broken] * 4
    yield "duplicate_key", x[:-1] + ',"prompt":"different"}', None, [broken]
    yield "escaped_duplicate_key", x[:-1] + r',"pro\u006dpt":"p"}', None, [broken]
    yield "nested_duplicate_key", x[:-1] + ',"more":{"a":1,"a":2}}', None, [broken]
    yield "non_objects", lines("1", "true", "null", "[]", '"x"'), None, [invalid] * 5
    yield "missing", '{"prompt":"p","rejected":"B"}', None, [invalid]
    yield "types", lines(row(0), row("p", False), row("p", "A", [])), None, [invalid] * 3
    yield "null_field", row("p", None), None, [invalid]
    yield "empty_prompt", row(""), None, [empty]
    yield "blank_answers", lines(row("p", "\r\n"), row("p", "A", "\t ")), None, [empty] * 2
    yield "type_before_empty", row("", None, ""), None, [invalid]
    yield "empty_before_equal", row("p", "", ""), None, [empty]
    yield "identical", row("p", "α", "α"), None, [equal]
    yield "invalid_not_indexed", lines("{", row("p", "A", "A")), x, [broken, equal]
    yield "continue_after_error", lines(x, "{", y, x), None, [broken, REVERSE, DUP]
    yield "same", lines(x, x, x), None, [DUP, DUP]
    yield "reverse", lines(x, y), None, [REVERSE]
    yield "different_prompt", lines(x, row("q", "B", "A")), None, []
    yield "same_prompt_only", lines(x, z), None, []
    yield "cross_same", x, x, [CROSS]
    yield "cross_reverse", x, y, [REVERSE]
    yield "cross_prompt", x, z, [SHARED]
    yield "earliest_prompt", lines("", z, y), row("p", "X", "Y"), [SHARED]
    yield "earliest_reverse", lines("", x, x), y, [DUP, REVERSE]
    yield "same_over_cross", x, lines("", x, x), [CROSS, DUP]
    yield "cross_over_reverse", lines(y, x), x, [REVERSE, CROSS]
    yield "reverse_over_shared", lines(z, x), y, [REVERSE]
    yield "warned_rows_indexed", x, lines(z, z), [SHARED, DUP]
    yield "reverse_in_eval", row("q"), lines(x, y), [REVERSE]
    yield "both_split_errors", lines("", "{"), lines("", "", "[]"), [broken, invalid]
    yield "ignore_metadata", lines(row(id=1), row(id=2)), None, [DUP]
    yield "key_order_and_escapes", x, r'{"rejected":"B","chosen":"\u0041","prompt":"p"}', [CROSS]
    yield "unicode", row("问题😀", "好", "差"), row("问题😀", "差", "好"), [REVERSE]
    yield "no_unicode_normalization", row("é"), row("e\u0301"), []
    yield "case_and_spaces", lines(x, row("P"), row("p "), row("p", "A ", "A")), None, []
    for separator in ("|", ":", "\t", "\n", "\x1f", "\0"):
        # A naive prompt + delimiter + answer key would collide here.
        a = row("x" + separator + "y", "z", "w")
        b = row("x", "y" + separator + "z", "w")
        yield f"separator_{ord(separator)}", a, b, []


def generated(rng, n):
    prompts = ["p", "q", "p ", "中文", "猫🐈", "a|b", "a", "one\ntwo"]
    answers = ["A", "B", "C", "a|b", "🙂", "A "]
    records = []
    for _ in range(n):
        kind = rng.randrange(20)
        if kind < 5:
            records.append(("", "\t", "{", "[]", row("p", " ", ""))[kind])
        else:
            records.append(row(rng.choice(prompts), rng.choice(answers), rng.choice(answers)))
    return rng.choice(["", "\ufeff"]) + rng.choice(["\n", "\r\n"]).join(records)


def fixture_test(train, evaluation, codes):
    def test(self):
        self.check_data(train, evaluation, codes)

    return test


class NativeTests(unittest.TestCase):
    exe: Path

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pairlint-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.train = self.root / "private-train-训练 样本.jsonl"
        self.evaluation = self.root / "private-eval-验证 样本.jsonl"
        self.output = self.root / "检查 结果.json"

    def invoke(self, *args, status, pipe=None):
        result = subprocess.run([self.exe, "check", *args], cwd=self.root,
                                capture_output=True, input=pipe, timeout=30,
                                stdin=subprocess.DEVNULL if pipe is None else None)
        self.assertEqual(result.returncode, status,
                         f"{args!r} stdout={result.stdout[:500]!r} stderr={result.stderr[:500]!r}")
        return result.stdout

    def compare_report(self, expected, actual, path="$"):
        """Compare all required fields and allow extra object keys, never extra issues."""
        self.assertIs(type(actual), type(expected), path)
        if isinstance(expected, dict):
            for key, value in expected.items():
                self.assertIn(key, actual, path)
                self.compare_report(value, actual[key], f"{path}.{key}")
        elif isinstance(expected, list):
            self.assertEqual(len(expected), len(actual), path)
            for i, (left, right) in enumerate(zip(expected, actual)):
                self.compare_report(left, right, f"{path}[{i}]")
        else:
            self.assertEqual(expected, actual, path)

    def check_data(self, train, evaluation=None, codes=None, *, strict=False, limit=None,
                   save=False, repeat=False):
        self.train.write_bytes(train.encode())
        args = [self.train.name, "--json"]
        if evaluation is not None:
            self.evaluation.write_bytes(evaluation.encode())
            args += ["--eval", self.evaluation.name]
        if strict:
            args.append("--strict")
        if limit is not None:
            args += ["--limit", str(limit)]
        if save:
            args += ["--out", self.output.name]
        expected = reference(train, evaluation, limit if limit is not None else 1000)
        if codes is not None:
            self.assertEqual([item["code"] for item in expected["issues"]], codes)
        counts = expected["summary"]
        status = int(bool(counts["errors"] or (strict and counts["warnings"])))
        output = self.invoke(*args, status=status)
        if repeat:
            self.assertEqual(output, self.invoke(*args, status=status))
        if save:
            output = self.output.read_bytes()
        parsed = json.loads(output.decode("utf-8"), parse_constant=reject_constant,
                            object_pairs_hook=unique_keys)
        self.compare_report(expected, parsed)
        self.assertEqual(self.train.read_bytes(), train.encode())
        if evaluation is not None:
            self.assertEqual(self.evaluation.read_bytes(), evaluation.encode())
        return output

    def test_random_differential(self):
        rng = random.Random(SEED)
        for number in range(RANDOM_CASES):
            train = generated(rng, rng.randint(15, 80))
            evaluation = generated(rng, rng.randint(10, 70))
            with self.subTest(seed=SEED, case=number):
                self.check_data(train, evaluation, strict=bool(number % 2),
                                limit=rng.choice([None, 1, 9, 41]))

    def test_strict_warning(self):
        self.check_data(row(), row(), strict=True)

    def test_strict_clean(self):
        self.check_data(row(), row("q"), strict=True)

    def test_block_only_selected_warnings(self):
        self.train.write_bytes(row().encode())
        self.evaluation.write_bytes(row(a="Other").encode())
        paths = (self.train.name, "--eval", self.evaluation.name)
        self.assertIn(b"PASS", self.invoke(*paths, "--fail-on", CROSS, status=0))
        self.assertIn(b"FAIL", self.invoke(*paths, "--fail-on", SHARED, status=1))
        self.evaluation.write_bytes(row().encode())
        self.assertIn(b"FAIL", self.invoke(*paths, "--fail-on", CROSS, status=1))

    def test_policy_ignores_detail_cap_and_preserves_json(self):
        self.train.write_bytes(lines(row(), row(), row(a="B", b="A")).encode())
        for limit in ("0", "1", "2"):
            args = (self.train.name, "--json", "--limit", limit)
            output = self.invoke(*args, status=0)
            self.assertEqual(output, self.invoke(*args, "--fail-on", SHARED,
                                                 "--fail-on", REVERSE, status=1))
            self.assertEqual(output, self.invoke(*args, "--fail-on", DUP, status=1))

    def test_policy_never_disables_errors(self):
        self.train.write_bytes(b"{")
        self.invoke(self.train.name, "--fail-on", CROSS, status=1)

    def test_policy_misconfiguration_is_not_silent(self):
        self.train.write_bytes(row().encode())
        for args in (("--fail-on",), ("--fail-on", "typo"),
                     ("--fail-on", CROSS, "--strict"), ("--strict", "--fail-on", DUP)):
            self.invoke(self.train.name, *args, status=2)

    def test_empty_inputs(self):
        self.check_data("", "")

    def test_invalid_utf8(self):
        self.train.write_bytes(row().encode() + b"\n\xff\n")
        self.invoke(self.train.name, "--json", status=2)

    def test_pipe_either_split_matches_files(self):
        first = row("中文 🦉" * 10000, "首选", "次选")
        train = "\ufeff" + first + "\r\n\r\n" + row("第二条")
        evaluation = lines("", first, row("第二条", "B", "A"))
        expected = self.check_data(train, evaluation, strict=True)
        for args, data in [(("-", "--eval", self.evaluation.name), train),
                           ((self.train.name, "--eval", "-"), evaluation)]:
            with self.subTest(args=args):
                actual = self.invoke(*args, "--strict", "--json", status=1, pipe=data.encode())
                self.assertEqual(json.loads(actual), json.loads(expected))

    def test_pipe_empty_and_bad_records(self):
        for train, status in [("", 0), (lines(row(), "", "{"), 1)]:
            output = self.invoke("-", "--json", status=status, pipe=train.encode())
            self.compare_report(reference(train), json.loads(output))

    def test_pipe_rejects_invalid_utf8_without_saving(self):
        self.invoke("-", "--out", self.output.name, status=2, pipe=b"\xff\n")
        self.assertFalse(self.output.exists())

    def test_pipe_cannot_be_reused_or_used_for_output(self):
        self.invoke("-", "--eval", "-", status=2, pipe=b"")
        self.invoke("-", "--out", "-", status=2, pipe=b"")
        self.assertFalse((self.root / "-").exists())

    def test_zero_limit(self):
        self.check_data(lines(row(), row(), "{"), row(), limit=0)

    def test_limit_hides_error_but_keeps_exit_code(self):
        self.check_data(lines(row(), row(), "{"), limit=1)

    def test_limit_exact_does_not_truncate(self):
        self.check_data(lines(row(), row()), limit=1)

    def test_default_limit(self):
        self.check_data(lines(*(["{"] * 1001)))

    def test_long_utf8_records(self):
        large = row("你🦉好" * 20_000)
        self.check_data(lines(large, "{", large), large, ["INVALID_JSON", DUP, CROSS])

    def test_save_json(self):
        self.check_data(row(), row(), save=True)

    def test_deterministic_and_private(self):
        secret = "PAIRLINT_SYNTHETIC_PRIVATE_MARKER"
        sample = row(secret, secret + "A", secret + "B")
        output = self.check_data(lines(sample, sample, sample[:-1]), sample, repeat=True)
        self.assertNotIn(secret.encode(), output)
        self.assertNotIn(b"private-train-", output)
        self.assertNotIn(b"private-eval-", output)

    def test_cli_errors(self):
        self.train.write_bytes(row().encode())
        name = self.train.name
        for args in [("missing.jsonl",), (name, "--eval", "missing.jsonl"),
                     (name, "--unknown"), (name, "--eval"), (name, "--out"),
                     (name, "--limit"), (name, "--limit", "x"), (name, "--limit", "-1")]:
            with self.subTest(args=args):
                self.invoke(*args, status=2)

    def test_output_protection(self):
        self.train.write_bytes(row().encode())
        self.evaluation.write_bytes(row("q").encode())
        self.output.write_bytes(b"DO NOT OVERWRITE\n")
        for path in (self.train, self.evaluation, self.output):
            before = path.read_bytes()
            with self.subTest(protected=path.name):
                self.invoke(self.train.name, "--eval", self.evaluation.name,
                            "--out", path.name, "--json", status=2)
                self.assertEqual(path.read_bytes(), before)

    def test_empty_input_is_still_protected(self):
        self.train.touch()
        self.invoke(self.train.name, "--out", self.train.name, "--json", status=2)
        self.assertEqual(self.train.read_bytes(), b"")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairlint", type=Path, help="path to the compiled native CLI")
    args = parser.parse_args()
    NativeTests.exe = args.pairlint.resolve()
    if not NativeTests.exe.is_file():
        parser.error(f"binary not found: {args.pairlint}")
    for name, *fixture in examples():
        setattr(NativeTests, "test_" + name, fixture_test(*fixture))
    print(f"Randomized cases: {RANDOM_CASES}, seed: {SEED}", flush=True)
    unittest.main(argv=[parser.prog])
