///|
let first = "{\"prompt\":\"题\",\"chosen\":\"a\",\"rejected\":\"b\"}"

///|
let reverse = "{\"prompt\":\"题\",\"chosen\":\"b\",\"rejected\":\"a\"}"

///|
let other = "{\"prompt\":\"题\",\"chosen\":\"x\",\"rejected\":\"a\"}"

///|
test "retains the earliest train location, even if the reverse exists" {
  let a = @pairlint.Audit()
  a.push(first, line=4)
  a.push(reverse, line=5)
  a.push(first, line=6, eval=true)
  a.push(first, line=9, eval=true)
  let r = a.report()
  assert_eq(r.issues[0].code, "REVERSED_PAIR")
  assert_eq(r.issues[1].code, "CROSS_SPLIT_PAIR")
  assert_eq(r.issues[1].related.unwrap().line, 4)
  assert_eq(r.issues[2].code, "DUPLICATE_PAIR")
  assert_eq(r.issues[2].related.unwrap().split, "eval")
  assert_eq(r.issues[2].related.unwrap().line, 6)
}

///|
test "blank rows are skipped without losing physical locations" {
  let a = @pairlint.Audit()
  a.push("\uFEFF" + first, line=1)
  a.push("\t ", line=2)
  a.push(other, line=3)
  a.push(reverse, line=10, eval=true)
  let r = a.report()
  assert_eq(r.summary.train_rows, 2)
  assert_eq(r.summary.eval_rows, 1)
  assert_eq(r.issues.length(), 1)
  assert_eq(r.issues[0].line, 10)
  assert_eq(r.issues[0].related.unwrap().line, 1)
}

///|
test "reports are independent snapshots including rule counts" {
  let a = @pairlint.Audit()
  a.push(first, line=1)
  let before = a.report()
  a.push(other, line=1, eval=true)
  a.push(other, line=2, eval=true)
  let after = a.report()
  assert_eq(before.issues.length(), 0)
  assert_eq(before.counts.length(), 0)
  assert_eq(after.issues[0].code, "SHARED_PROMPT")
  assert_eq(after.issues[1].code, "DUPLICATE_PAIR")
  assert_false(after.failed())
  assert_true(after.failed(strict=true))
}

///|
test "an invalid row never creates cross-split evidence" {
  let a = @pairlint.Audit()
  a.push("{\"prompt\":\"题\",\"chosen\":\"a\",\"rejected\":\"a\"}", line=1)
  a.push(first, line=1, eval=true)
  let r = a.report()
  assert_eq(r.summary.valid_rows, 1)
  assert_eq(r.summary.warnings, 0)
  assert_eq(r.issues[0].code, "IDENTICAL_ANSWERS")
  assert_true(r.issues[0].related is None)
}

///|
test "zero detail retains totals, failure and independent per-rule counts" {
  let a = @pairlint.Audit(limit=0)
  a.push("not json", line=1)
  a.push("[]", line=2)
  a.push("{}", line=3)
  let r = a.report()
  assert_eq(r.issues.length(), 0)
  assert_true(r.failed())
  assert_true(r.summary.truncated)
  assert_eq(r.counts.get("INVALID_RECORD"), Some(2))
  assert_eq(r.counts.get("INVALID_JSON"), Some(1))
}

///|
test "duplicate field names and non-string values are not trusted" {
  let a = @pairlint.Audit()
  a.push(
    "{\"prompt\":\"q\",\"prompt\":\"p\",\"chosen\":\"a\",\"rejected\":\"b\"}",
    line=1,
  )
  a.push("{\"prompt\":\"p\",\"chosen\":[1],\"rejected\":\"b\"}", line=2)
  a.push("{\"prompt\":\"p\",\"chosen\":\"  \",\"rejected\":\"b\"}", line=3)
  let r = a.report()
  assert_eq(r.issues[0].code, "INVALID_JSON")
  assert_eq(r.issues[1].code, "INVALID_RECORD")
  assert_eq(r.issues[2].code, "EMPTY_FIELD")
}

///|
test "typed keys do not collide across embedded separators" {
  let a = @pairlint.Audit()
  a.push("{\"prompt\":\"p|a\",\"chosen\":\"b\",\"rejected\":\"c\"}", line=1)
  a.push("{\"prompt\":\"p\",\"chosen\":\"a|b\",\"rejected\":\"c\"}", line=2)
  assert_eq(a.report().issues.length(), 0)
}

///|
test "eligibility for strict mode is independent of retained details" {
  let a = @pairlint.Audit(limit=1)
  a.push(first, line=1)
  a.push(first, line=2)
  a.push("{", line=3)
  let r = a.report()
  assert_eq(r.issues.length(), 1)
  assert_eq(r.issues[0].severity, "warning")
  assert_eq(r.summary.errors, 1)
  assert_true(r.failed())
}

///|
test "structured input and decoded JSONL yield the same complete report" {
  let raw = @pairlint.Audit()
  let decoded = @pairlint.Audit()
  raw.push(first, line=1)
  raw.push(reverse, line=4)
  raw.push("{\"prompt\":\"空\",\"chosen\":\"\\t\",\"rejected\":\"b\"}", line=5)
  raw.push("{\"prompt\":\"同\",\"chosen\":\"x\",\"rejected\":\"x\"}", line=6)
  raw.push(first, line=2, eval=true)
  raw.push(other, line=3, eval=true)
  raw.push(other, line=4, eval=true)
  decoded.push_pair(prompt="题", chosen="a", rejected="b", line=1)
  decoded.push_pair(prompt="题", chosen="b", rejected="a", line=4)
  decoded.push_pair(prompt="空", chosen="\t", rejected="b", line=5)
  decoded.push_pair(prompt="同", chosen="x", rejected="x", line=6)
  decoded.push_pair(prompt="题", chosen="a", rejected="b", line=2, eval=true)
  decoded.push_pair(prompt="题", chosen="x", rejected="a", line=3, eval=true)
  decoded.push_pair(prompt="题", chosen="x", rejected="a", line=4, eval=true)
  assert_eq(decoded.report().as_json(), raw.report().as_json())
}

///|
test "mixed inputs share indexes, line numbers, limits and redaction" {
  let scan = @pairlint.Audit(limit=2)
  scan.push_pair(prompt="原文\n不导出", chosen=" A", rejected="B", line=7)
  scan.push(
    "{\"prompt\":\"原文\\n不导出\",\"chosen\":\"B\",\"rejected\":\" A\"}",
    line=9,
  )
  scan.push(first, line=12)
  scan.push_pair(prompt="题", chosen="a", rejected="b", line=1, eval=true)
  scan.push_pair(prompt="", chosen="", rejected="", line=3, eval=true)
  let report = scan.report()
  assert_eq(report.issues[0].code, "REVERSED_PAIR")
  assert_eq(report.issues[0].related.unwrap().line, 7)
  assert_eq(report.issues[1].code, "CROSS_SPLIT_PAIR")
  assert_eq(report.issues[1].related.unwrap().line, 12)
  assert_eq(report.summary.train_rows, 3)
  assert_eq(report.summary.eval_rows, 2)
  assert_eq(report.summary.valid_rows, 4)
  assert_eq(report.counts.get("EMPTY_FIELD"), Some(1))
  assert_true(report.summary.truncated)
  assert_true(report.failed())
  assert_false(report.as_json().contains("不导出"))
}
