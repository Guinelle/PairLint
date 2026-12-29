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
