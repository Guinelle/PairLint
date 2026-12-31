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
    prompt: str | tuple[tuple[str, str], ...]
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


def blank_field(value):
    # Python also treats four ASCII information separators as whitespace.
    # Keep these significant. JSONL blank-line handling uses SPACE separately.
    return all(ch.isspace() and ch not in "\x1c\x1d\x1e\x1f" for ch in value)


class MessageError(ValueError):
    """The two arguments are a public rule name and an input-independent path."""


def messages(items, field, *, answer=False):
    """Validate a message sequence, preserving only role and unmodified content."""
    if not items or (answer and len(items) != 1):
        raise MessageError("INVALID_TURN", field)
    parsed = []
    next_role = "assistant" if answer else "user"
    for index, message in enumerate(items):
        path = f"{field}[{index}]"
        if not isinstance(message, dict):
            raise MessageError("INVALID_MESSAGE", path)
        role, body = message.get("role"), message.get("content")
        if role not in ("system", "user", "assistant"):
            raise MessageError("INVALID_MESSAGE", path + ".role")
        if message.get("tool_calls") not in (None, []):
            raise MessageError("INVALID_MESSAGE", path + ".tool_calls")
        if message.get("function_call") is not None:
            raise MessageError("INVALID_MESSAGE", path + ".function_call")
        if not isinstance(body, str) or blank_field(body):
            raise MessageError("INVALID_MESSAGE", path + ".content")
        if not (index == 0 and role == "system" and not answer) and role != next_role:
            raise MessageError("INVALID_TURN", path + ".role")
        parsed.append((role, body))
        next_role = "assistant" if role == "user" else "user"
    if parsed[-1][0] != ("user" if field == "prompt" else "assistant"):
        raise MessageError("INVALID_TURN", field)
    return tuple(parsed)


def conversation(obj):
    explicit = "prompt" in obj
    context = messages(obj["prompt"], "prompt") if explicit else None
    chosen = messages(obj["chosen"], "chosen", answer=explicit)
    rejected = messages(obj["rejected"], "rejected", answer=explicit)
    if not explicit:
        context, other = chosen[:-1], rejected[:-1]
        for i in range(max(len(context), len(other))):
            if i >= min(len(context), len(other)) or context[i] != other[i]:
                raise MessageError("CONTEXT_MISMATCH", f"rejected[{i}]")
    return context, chosen[-1][1], rejected[-1][1]


def parse_row(split, number, text):
    try:
        obj = json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_keys)
        # Python decodes valid surrogate pairs but also allows lone surrogates.
        # Check every decoded key and value, including otherwise ignored metadata.
        json.dumps(obj, ensure_ascii=False).encode("utf-8")
    except ValueError:
        return "INVALID_JSON"
    if not isinstance(obj, dict):
        return "INVALID_RECORD"
    if all(isinstance(obj.get(k), str) for k in FIELDS):
        row = Row(split, number, *(obj[k] for k in FIELDS))
        if any(blank_field(value) for value in row[2:]):
            return "EMPTY_FIELD"
    elif all(isinstance(obj.get(k), list) for k in FIELDS if k != "prompt" or k in obj):
        row = Row(split, number, *conversation(obj))
    else:
        return "INVALID_RECORD"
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
            details = {}
            try:
                current = parse_row(split, line, text)
            except MessageError as exc:
                current, details["at"] = exc.args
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
                               related=related, **details))
    summary.update(valid_rows=len(history), truncated=len(issues) > limit)
    counts = Counter(item["code"] for item in issues)
    return {"schema_version": 1, "summary": summary, "issues": issues[:limit],
            "counts": dict(counts)}


def row(p="p", a="A", b="B", **extra):
    return json.dumps(dict(prompt=p, chosen=a, rejected=b, **extra), ensure_ascii=False)


def lines(*records):
    return "\n".join(records)


def msg(role, content, **extra):
    return dict(role=role, content=content, **extra)


def chat(context, a="A", b="B", *, implicit=False):
    left, right = [msg("assistant", a)], [msg("assistant", b)]
    if implicit:
        return json.dumps(dict(chosen=context + left, rejected=context + right), ensure_ascii=False)
    return row(context, left, right)


def chat_examples():
    u, a, b = msg("user", "p"), msg("assistant", "A"), msg("assistant", "B")
    sys = msg("system", "总是以中文回答")
    ctx = [sys, u, a, msg("user", "再解释一下？🦉")]
    x, y = chat(ctx), chat(ctx, "B", "A", implicit=True)
    z = chat(ctx, "A", "Z", implicit=True)
    other = chat(ctx, implicit=True)
    simple = chat([u])
    mismatch = "CONTEXT_MISMATCH"
    bad, turn = "INVALID_MESSAGE", "INVALID_TURN"
    yield "chat_explicit_implicit", x, other, [CROSS]
    yield "chat_implicit_explicit", lines(other, x), y, [DUP, REVERSE]
    yield "chat_same_over_cross", x, lines("", other, x), [CROSS, DUP]
    yield "chat_cross_over_reverse", lines(y, x), other, [REVERSE, CROSS]
    yield "chat_reverse_over_shared", lines(z, x), y, [REVERSE]
    yield "chat_earliest_reverse", lines("", x, other), y, [DUP, REVERSE]
    yield "chat_eval_reverse", simple, lines(z, x, y), [REVERSE]
    yield "chat_shared", x, z, [SHARED]
    yield "chat_prompt_types", lines(row(), row(json.dumps([u]))), simple, []
    yield "chat_preserve_spaces", simple, chat([msg("user", "p ")]), []
    yield "chat_distinct_history", x, chat(ctx[1:]), []
    yield "chat_metadata", simple, row([dict(u, id=1)], [dict(a, score=3)], [b]), [CROSS]
    no_tools = row([u], [dict(a, tool_calls=[], function_call=None)], [dict(b, tool_calls=None)])
    yield "chat_empty_tools", simple, no_tools, [CROSS]
    yield "chat_tool_row_not_indexed", row([u], [dict(a, tool_calls=[{}])], [b]), simple, [bad]
    yield "chat_nonblank_controls", chat([msg("user", "\x1e")], "\x1f", "\u200b"), None, []
    yield "chat_exact_unicode_space", simple, chat([msg("user", "p\u3000")]), []
    yield "chat_mixed", lines(row([u]), row(None, [u, a], [u, b]),
                              row("p", [a], [b]), row([u], [a], "B"),
                              '{"chosen":"A","rejected":"B"}'), None, ["INVALID_RECORD"] * 5
    yield "chat_equal", lines(chat([u], "A", "A"), chat(ctx, "a", "a", implicit=True)), \
        None, ["IDENTICAL_ANSWERS"] * 2
    divergent = json.dumps(dict(chosen=[u, a], rejected=[msg("user", "x"), b]))
    yield "chat_invalid_not_indexed", lines(row([u], [a], [{}]), divergent,
                                           chat([u], "B", "B")), simple, \
        [bad, mismatch, "IDENTICAL_ANSWERS"]
    yield "chat_duplicate_key", simple.replace('"role":', '"role":"user","role":', 1), \
        None, ["INVALID_JSON"]
    # Pin paths explicitly, including conflicts between multiple invalid fields.
    paths = [
        (row([msg("user", "\u3000")], [a], [b]), bad, "prompt[0].content"),
        (row([u], [msg("assistant", "\u00a0")], [b]), bad, "chosen[0].content"),
        (row([u], [a], [msg("assistant", "\u2000\u202f")]), bad, "rejected[0].content"),
        (row([u], [dict(a, tool_calls=[{}])], [b]), bad, "chosen[0].tool_calls"),
        (row([u, dict(a, function_call={}), u], [a], [b]), bad, "prompt[1].function_call"),
        (row([u], [a], [dict(b, tool_calls=False)]), bad, "rejected[0].tool_calls"),
        (row([u], [dict(a, tool_calls=[], function_call=False)], [b]), bad, "chosen[0].function_call"),
        (row([dict(u, role="tool", tool_calls=[{}])], [a], [b]), bad, "prompt[0].role"),
        (row([dict(u, tool_calls={}, function_call={}, content="")], [a], [b]), bad, "prompt[0].tool_calls"),
        (row([u], [a], [dict(b, content=None, function_call="")]), bad, "rejected[0].function_call"),
        (json.dumps(dict(chosen=[u, a], rejected=[u, dict(b, tool_calls=[{}])])),
         bad, "rejected[1].tool_calls"),
        (row([42], [a], [b]), bad, "prompt[0]"),
        (row([{}], [a], [b]), bad, "prompt[0].role"),
        (row([msg("tool", "x")], [a], [b]), bad, "prompt[0].role"),
        (row([{"role": "user"}], [a], [b]), bad, "prompt[0].content"),
        (row([u, msg("user", "\t ")], [], [b]), bad, "prompt[1].content"),
        (row([u], [dict(a, content=False)], []), bad, "chosen[0].content"),
        (row([u], [a], [dict(b, content=["B"])]), bad, "rejected[0].content"),
        (row([], [], []), turn, "prompt"),
        (row([sys], [a], [b]), turn, "prompt"),
        (row([a], [a], [b]), turn, "prompt[0].role"),
        (row([u, u, None], [a], [b]), turn, "prompt[1].role"),
        (row([u, sys], [], []), turn, "prompt[1].role"),
        (row([u, a], [a], [b]), turn, "prompt"),
        (row([u], [None, a], [b]), turn, "chosen"),
        (row([u], [u], [b]), turn, "chosen[0].role"),
        (row([u], [a], [sys]), turn, "rejected[0].role"),
        (row([u], [a], []), turn, "rejected"),
        (json.dumps(dict(chosen=[], rejected=[u, b])), turn, "chosen"),
        (json.dumps(dict(chosen=[u, a], rejected=[u])), turn, "rejected"),
        (json.dumps(dict(chosen=[u, a], rejected=[sys, u, {}])), bad, "rejected[2].role"),
        (divergent, mismatch, "rejected[0]"),
        (json.dumps(dict(chosen=[u, a], rejected=[u, a, u, a])), mismatch, "rejected[1]"),
        (json.dumps(dict(chosen=[u, a, u, b], rejected=[u, b])), mismatch, "rejected[1]"),
        (json.dumps(dict(chosen=[u, a, u, a], rejected=[u, b, u, a])), mismatch, "rejected[1]"),
    ]
    batch = lines(*(sample for sample, _, _ in paths))
    report = reference(batch)
    assert [(i["code"], i["at"]) for i in report["issues"]] == [(c, p) for _, c, p in paths]
    yield "chat_error_paths", batch, None, [code for _, code, _ in paths]
    for separator in ("|", ":", "\t", "\n", "\x1f", "\0"):
        def pair(first, second):
            return chat([msg("user", first), msg("assistant", second), u])
        yield f"chat_separator_{ord(separator)}", pair("x" + separator + "y", "z"), \
            pair("x", "y" + separator + "z"), []


def examples():
    """Each fixture also pins the expected codes independently of the oracle."""
    yield from chat_examples()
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
    yield "unpaired_surrogate", lines(
        r'{"prompt":"\ud800","chosen":"A","rejected":"B"}',
        r'{"prompt":"p","chosen":"A","rejected":"\udc00"}',
        x[:-1] + r',"meta":{"\ud800":1}}',
        x[:-1] + r',"meta":[{"note":"\udc00"}]}',
    ), None, [broken] * 4
    yield "surrogate_pair_and_literal_escape", lines(
        r'{"prompt":"\ud83d\ude00","chosen":"A","rejected":"B"}',
        row("😀"),
        row(r"\ud800"),
    ), None, [DUP]
    yield "non_objects", lines("1", "true", "null", "[]", '"x"'), None, [invalid] * 5
    yield "missing", '{"prompt":"p","rejected":"B"}', None, [invalid]
    yield "types", lines(row(0), row("p", False), row("p", "A", [])), None, [invalid] * 3
    yield "null_field", row("p", None), None, [invalid]
    yield "empty_prompt", row(""), None, [empty]
    spaces = ("\t\n\v\f\r \x85\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
              "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000")
    yield "unicode_whitespace", lines(*(row(c) for c in spaces)), None, [empty] * 25
    yield "unicode_blank_answers", lines(row("p", "\u3000"), row("p", "A", "\xa0")), None, [empty] * 2
    significant = "\x1c\x1d\x1e\x1f\u200b\ufeff"
    yield "significant_controls", lines(*(row(c) for c in significant)), None, []
    yield "unicode_exact_answers", row("p", "A\u3000", "A"), row("p", "A", "A\u3000"), [REVERSE]
    yield "line_whitespace_stays_json", lines(" ", "\u00a0", "\u3000"), None, [broken, broken]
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
        elif kind < 12:
            records.append(row(rng.choice(prompts), rng.choice(answers), rng.choice(answers)))
        else:
            ctx = [msg("user", rng.choice(prompts))]
            if rng.randrange(3) == 0:
                ctx = [msg("system", "sys"), msg("user", "u"), msg("assistant", "a")] + ctx
            raw = chat(ctx, rng.choice(answers), rng.choice(answers), implicit=bool(rng.randrange(2)))
            if kind < 15:
                data = json.loads(raw)
                target = rng.choice(list(data))
                item = rng.choice(data[target])
                item["role" if kind == 12 else "content"] = rng.choice([None, "", [], "user", " "])
                raw = json.dumps(data)
            records.append(raw)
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
        # In particular, legacy errors and pair warnings must not expose an "at" path.
        self.assertEqual(expected["issues"], parsed["issues"])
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

    def test_zero_limit_text_lists_full_rule_counts(self):
        train = lines(row(), row(), row(), row(a="B", b="A"))
        for tail, flags, status in (("", (), 0), ("", ("--fail-on", REVERSE), 1), ("{", (), 1)):
            with self.subTest(tail=tail, flags=flags):
                output = self.invoke("-", "--limit", "0", *flags, status=status,
                                     pipe=lines(train, tail).encode())
                expected = ["  DUPLICATE_PAIR  2", "  REVERSED_PAIR  1"]
                if tail:
                    expected.append("  INVALID_JSON  1")
                counts = [line for line in output.decode().splitlines() if line.startswith("  ")]
                self.assertEqual(counts, sorted(expected))
                self.assertNotIn(b"train:", output)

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

    def test_chat_private(self):
        secret = "SYNTHETIC_CHAT_PAYLOAD"
        context = [msg("user", secret)]
        good = chat(context, secret + "1", secret + "2")
        malformed = row(context, [msg(secret, "A")], [])
        output = self.check_data(lines(good, malformed), good, ["INVALID_MESSAGE", CROSS])
        self.assertNotIn(secret.encode(), output)

    def verify_saved(self, status, *args):
        result = subprocess.run([self.exe, "verify", *args], cwd=self.root,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn(b"PRIVATE", result.stdout + result.stderr)
        return result.stdout if status == 0 else result.stderr

    def test_verify_checks_structure_not_training_quality(self):
        for limit in (0, 1, 1000):
            data = self.invoke("-", "--json", "--limit", str(limit), status=1,
                               pipe=lines(row(), row(), "{").encode())
            for bom in (b"", b"\xef\xbb\xbf"):
                self.output.write_bytes(bom + data)
                self.assertIn(b"VALID", self.verify_saved(0, self.output))
                self.assertEqual(self.output.read_bytes(), bom + data)

    def test_verify_rejects_bad_reports_without_echoing_input(self):
        raw = json.dumps(reference("{")).encode()
        for bad in (b"", b"PRIVATE", b"\xef\xbb\xbf" * 2 + raw,
                    raw.replace(b'"errors": 1', b'"errors": 0, "errors": 1'),
                    raw.replace(b'"line": 1', b'"line": 0')):
            self.output.write_bytes(bad)
            self.assertIn(b"INVALID", self.verify_saved(1, self.output))

    def test_verify_usage_encoding_and_size(self):
        for args in ((), ("-",), ("missing",), ("PRIVATE", "--json")):
            self.verify_saved(2, *args)
        self.output.write_bytes(b"\xff")
        self.verify_saved(2, self.output)
        with self.output.open("wb") as f:
            f.truncate(64 * 1024 * 1024 + 1)
        self.assertIn(b"64 MiB", self.verify_saved(2, self.output))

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
