///|
/// Thin browser adapter. The native and browser frontends share every rule.
#export_name("audit_text")
pub fn audit_text(train : String, eval : String) -> String {
  let check = @pairlint.Audit()
  for n, row in train.split("\n") {
    check.push(row.to_owned(), line=n + 1)
  }
  for n, row in eval.split("\n") {
    check.push(row.to_owned(), line=n + 1, eval=true)
  }
  check.report().as_json()
}

///|
/// Pass the original text through the same validator as the CLI before
/// JSON.parse can collapse duplicate keys or round numbers in the browser.
#export_name("verify_report")
pub fn verify_report(raw : String) -> String {
  @report.verify(raw)
}
