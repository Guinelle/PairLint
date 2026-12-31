///|
test "review only the matching history, across two input formats" {
  let report = review()
  assert_eq(report.summary.valid_rows, 3)
  assert_eq(report.summary.errors, 0)
  assert_eq(report.summary.warnings, 1)
  assert_eq(report.issues.length(), 1)
  let issue = report.issues[0]
  assert_eq(issue.code, "REVERSED_PAIR")
  assert_eq(issue.split, "eval")
  assert_eq(issue.line, 7)
  let source = issue.related.unwrap()
  assert_eq(source.split, "train")
  assert_eq(source.line, 18)
  assert_false(report.failed())
  assert_true(report.failed(strict=true))
}
