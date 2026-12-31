///|
/// A full report and a limited one use the same totals. Treat the per-rule
/// counts as a budget, consuming one unit for each visible diagnosis.
priv struct Totals {
  train : Int32
  eval : Int32
  errors : Int32
  warnings : Int32
  truncated : Bool
}

///|
fn totals(raw : Json) -> Totals? {
  guard raw is Object(fields) &&
    number(fields.get("train_rows")) is Some(train) &&
    number(fields.get("eval_rows")) is Some(eval) &&
    number(fields.get("valid_rows")) is Some(valid) &&
    number(fields.get("errors")) is Some(errors) &&
    number(fields.get("warnings")) is Some(warnings) &&
    fields.get("truncated") is Some(True | False) else {
    return None
  }
  // A warning always has an earlier valid source, so at least the first
  // valid row must be warning-free, even when no issues are retained.
  if train > 2147483647 - eval ||
    errors > train + eval ||
    valid != train + eval - errors ||
    (warnings > 0 && warnings >= valid) {
    return None
  }
  Some({
    train,
    eval,
    errors,
    warnings,
    truncated: fields.get("truncated") is Some(True),
  })
}

///|
fn budgets(raw : Json, s : Totals) -> Map[String, Int32]? {
  guard raw is Object(fields) else { return None }
  let left : Map[String, Int32] = Map([])
  let mut errors = s.errors
  let mut warnings = s.warnings
  for code, value in fields {
    guard number(Some(value)) is Some(n) else { return None }
    match severity(code) {
      "error" if n <= errors => errors -= n
      "warning" if n <= warnings => warnings -= n
      _ => return None
    }
    left[code] = n
  }
  // Exact cross-split matches consume two different valid records each.
  let valid = s.train + s.eval - s.errors
  if errors != 0 ||
    warnings != 0 ||
    left.get_or_default("CROSS_SPLIT_PAIR", 0) > valid / 2 {
    return None
  }
  Some(left)
}

///|
/// Each entry is a visible issue code or "" for an earlier, unflagged
/// record referenced by one or more issues. Empty physical lines are skipped,
/// so only distinct referenced rows count against the split size.
priv struct Prefix {
  train : Map[Int32, String]
  eval : Map[Int32, String]
  paired : Map[Int32, Bool]
  mut last : Position?
  mut train_errors : Int32
  mut train_duplicates : Int32
}

///|
fn Prefix::rows(self : Prefix, pos : Position) -> Map[Int32, String] {
  if pos.eval {
    self.eval
  } else {
    self.train
  }
}

///|
/// In a split, only the first copy is indexed. A duplicate cannot itself
/// be the original, and a second cross-split copy would be a duplicate.
fn Prefix::link(
  self : Prefix,
  code : String,
  pos : Position,
  source : Position,
) -> Bool {
  if !source.before(pos) {
    return false
  }
  let rows = self.rows(source)
  let earlier = rows.get_or_default(source.line, "")
  if severity(earlier) == "error" || earlier == "DUPLICATE_PAIR" {
    return false
  }
  match code {
    "DUPLICATE_PAIR" => if source.eval != pos.eval { return false }
    "CROSS_SPLIT_PAIR" => {
      if !pos.eval || source.eval || self.paired.contains(source.line) {
        return false
      }
      self.paired[source.line] = true
    }
    "SHARED_PROMPT" =>
      if !pos.eval || source.eval || earlier != "" {
        return false
      }
    "REVERSED_PAIR" =>
      if earlier != "" && earlier != "SHARED_PROMPT" {
        return false
      }
    _ => return false
  }
  rows[source.line] = earlier
  true
}

///|
fn Prefix::accept(
  self : Prefix,
  raw : Json,
  left : Map[String, Int32],
) -> String {
  guard raw is Object(fields) &&
    position(fields) is Some(pos) &&
    fields.get("code") is Some(String(code)) &&
    fields.get("severity") is Some(String(level)) &&
    left.get(code) is Some(n) &&
    n > 0 &&
    level == severity(code) &&
    valid_field(code, fields.get("at")) else {
    return "issue"
  }
  if self.last is Some(prev) && !prev.before(pos) {
    return "order"
  }
  if level == "error" {
    guard fields.get("related") is Some(Null) else { return "related" }
    if !pos.eval {
      self.train_errors += 1
    }
  } else {
    guard fields.get("related") is Some(Object(refs)) &&
      position(refs) is Some(source) &&
      self.link(code, pos, source) else {
      return "related"
    }
  }
  if !pos.eval && code == "DUPLICATE_PAIR" {
    self.train_duplicates += 1
  }
  self.rows(pos)[pos.line] = code
  self.last = Some(pos)
  left[code] = n - 1
  ""
}

///|
/// Hidden issues are a suffix. After the first visible eval issue, no hidden
/// issue can belong to train. Each exact cross-split pair needs a distinct
/// valid train source, whereas shared prompts can reuse one source.
fn Prefix::fits(
  self : Prefix,
  s : Totals,
  left : Map[String, Int32],
  hidden : Int32,
) -> Bool {
  let train_free = s.train - self.train.length()
  let eval_free = s.eval - self.eval.length()
  let exact = left.get_or_default("CROSS_SPLIT_PAIR", 0)
  let cross = exact + left.get_or_default("SHARED_PROMPT", 0)
  if train_free < 0 ||
    eval_free < 0 ||
    cross > eval_free ||
    exact + self.paired.length() >
    s.train - self.train_errors - self.train_duplicates {
    return false
  }
  let reserve = if cross > 0 && self.train.length() == self.train_errors {
    1
  } else {
    0
  }
  if train_free < reserve {
    return false
  }
  let available_train = if self.eval.is_empty() {
    train_free - reserve
  } else {
    0
  }
  hidden <= eval_free + available_train
}

///|
/// Verify a saved v1 report without access to the original training examples.
/// The return value is empty on success or a fixed, non-sensitive error code.
/// This checks structural consistency, not whether a finding is true.
pub fn verify(raw : String) -> String {
  let input = raw.strip_prefix("\uFEFF").unwrap_or(raw[:])
  let root = @json.parse(
    input,
    reject_duplicate_keys=true,
    preserve_number_repr=true,
  ) catch {
    _ => return "json"
  }
  guard root is Object(fields) &&
    number(fields.get("schema_version")) == Some(1) &&
    fields.get("issues") is Some(Array(issues)) else {
    return "schema"
  }
  guard fields.get("summary") is Some(summary) && totals(summary) is Some(s) else {
    return "summary"
  }
  guard fields.get("counts") is Some(counts) && budgets(counts, s) is Some(left) else {
    return "counts"
  }
  let hidden = s.errors + s.warnings - issues.length()
  if hidden < 0 || s.truncated != (hidden > 0) {
    return "truncated"
  }
  let prefix : Prefix = {
    train: {},
    eval: {},
    paired: {},
    last: None,
    train_errors: 0,
    train_duplicates: 0,
  }
  for issue in issues {
    let error = prefix.accept(issue, left)
    if error != "" {
      return error
    }
  }
  if !prefix.fits(s, left, hidden) {
    return "capacity"
  }
  ""
}
