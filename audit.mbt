///|
/// A physical, one-based source location. Split labels deliberately replace paths.
#derive(ToJson)
pub struct Location {
  split : String
  line : Int32
}

///|
pub struct Issue {
  code : String
  severity : String
  split : String
  line : Int32
  related : Location?
  at : String?
}

///|
/// Keep an explicit null for unpaired issues in the wire format.
pub impl @json.ToJson for Issue with fn to_json(i) {
  let fields : Map[String, Json] = {
    "code": @json.Json(i.code),
    "severity": @json.Json(i.severity),
    "split": @json.Json(i.split),
    "line": @json.Json(i.line),
    "related": match i.related {
      Some(location) => @json.Json(location)
      None => @json.null
    },
  }
  if i.at is Some(at) {
    fields["at"] = @json.Json(at)
  }
  Json::object(fields)
}

///|
#derive(ToJson)
pub struct Summary {
  train_rows : Int32
  eval_rows : Int32
  valid_rows : Int32
  errors : Int32
  warnings : Int32
  truncated : Bool
}

///|
#derive(ToJson)
pub struct Report {
  schema_version : Int32
  summary : Summary
  issues : Array[Issue]
  counts : Map[String, Int32]
}

///|
/// Reports contain neither input text nor filenames. Counts include hidden issues.
pub fn Report::as_json(self : Report) -> String {
  @json.to_json(self).stringify()
}

///|
pub fn Report::failed(self : Report, strict~ : Bool = false) -> Bool {
  self.summary.errors > 0 || (strict && self.summary.warnings > 0)
}

///|
/// Use structured keys: a delimiter joined key is ambiguous for multiline/code data.
#derive(Eq, Hash)
priv enum PromptKey {
  Plain(String)
  Conversation(Array[(String, String)])
}

///|
priv struct Index {
  pairs : Map[(PromptKey, String, String), Int32]
  prompts : Map[PromptKey, Int32]
}

///|
fn Index::empty() -> Index {
  { pairs: {}, prompts: {}, }
}

///|
/// Feed the complete training split before the evaluation split. Only the first
/// location of each exact tuple is retained. Memory scales with unique text.
struct Audit {
  train : Index
  eval : Index
  counts : Map[String, Int32]
  issues : Array[Issue]
  limit : Int32
  mut train_rows : Int32
  mut eval_rows : Int32
  mut errors : Int32
  mut warnings : Int32
}

///|
pub fn Audit::Audit(limit~ : Int32 = 1000) -> Audit {
  {
    train: Index::empty(),
    eval: Index::empty(),
    counts: {},
    issues: [],
    limit: if limit < 0 {
      0
    } else {
      limit
    },
    train_rows: 0,
    eval_rows: 0,
    errors: 0,
    warnings: 0,
  }
}

///|
fn Audit::record(
  self : Audit,
  pos : Location,
  code : String,
  related : Location?,
  at? : String,
) -> Unit {
  let severity = if related is None {
    self.errors += 1
    "error"
  } else {
    self.warnings += 1
    "warning"
  }
  self.counts[code] = self.counts.get_or_default(code, 0) + 1
  if self.issues.length() < self.limit {
    self.issues.push({
      code,
      severity,
      split: pos.split,
      line: pos.line,
      related,
      at,
    })
  }
}

///|
/// The first matching rule wins. Search train first on ties since it is read first.
fn Audit::compare_pair(
  self : Audit,
  pos : Location,
  p : PromptKey,
  a : String,
  b : String,
) -> Unit {
  let is_eval = pos.split == "eval"
  let idx = if is_eval { self.eval } else { self.train }
  let pair = (p, a, b)
  if idx.pairs.get(pair) is Some(line) {
    self.record(pos, "DUPLICATE_PAIR", Some({ split: pos.split, line, }))
    return
  }
  // A warned record is still evidence for later records.
  idx.pairs[pair] = pos.line
  if !is_eval && self.train.prompts.get(p) is None {
    self.train.prompts[p] = pos.line
  }
  if is_eval && self.train.pairs.get(pair) is Some(line) {
    self.record(pos, "CROSS_SPLIT_PAIR", Some({ split: "train", line, }))
  } else if self.train.pairs.get((p, b, a)) is Some(line) {
    self.record(pos, "REVERSED_PAIR", Some({ split: "train", line, }))
  } else if is_eval && self.eval.pairs.get((p, b, a)) is Some(line) {
    self.record(pos, "REVERSED_PAIR", Some({ split: "eval", line, }))
  } else if is_eval && self.train.prompts.get(p) is Some(line) {
    self.record(pos, "SHARED_PROMPT", Some({ split: "train", line, }))
  }
}

///|
fn Audit::begin_row(self : Audit, line : Int32, eval : Bool) -> Location {
  if eval {
    self.eval_rows += 1
    { split: "eval", line, }
  } else {
    self.train_rows += 1
    { split: "train", line, }
  }
}

///|
/// Keep the original value for comparison, only use trimming for validation.
fn blank_text(value : String) -> Bool {
  value[:].trim_start_by(Char::is_whitespace).is_empty()
}

///|
fn Audit::check_fields(
  self : Audit,
  pos : Location,
  prompt : String,
  chosen : String,
  rejected : String,
) -> Unit {
  if blank_text(prompt) || blank_text(chosen) || blank_text(rejected) {
    self.record(pos, "EMPTY_FIELD", None)
  } else if chosen == rejected {
    self.record(pos, "IDENTICAL_ANSWERS", None)
  } else {
    self.compare_pair(pos, Plain(prompt), chosen, rejected)
  }
}

///|
/// Check an already decoded preference pair without a JSON round trip.
/// Supply a one-based source position within its split, as with push.
/// An empty field counts as an invalid record, never as a skipped line.
pub fn Audit::push_pair(
  self : Audit,
  prompt~ : String,
  chosen~ : String,
  rejected~ : String,
  line~ : Int32,
  eval~ : Bool = false,
) -> Unit {
  self.check_fields(self.begin_row(line, eval), prompt, chosen, rejected)
}

///|
/// Accept one decoded physical line. Only an initial file BOM may be stripped.
/// Skip whitespace-only lines without renumbering later diagnostics.
pub fn Audit::push(
  self : Audit,
  text : String,
  line~ : Int32,
  eval~ : Bool = false,
) -> Unit {
  let row = if line == 1 && text.strip_prefix("\uFEFF") is Some(rest) {
    rest
  } else {
    text[:]
  }
  if row.trim().is_empty() {
    return
  }
  let pos = self.begin_row(line, eval)
  let value = @json.parse(row, reject_duplicate_keys=true) catch {
    _ => {
      self.record(pos, "INVALID_JSON", None)
      return
    }
  }
  self.consume(pos, value)
}

///|
/// Accept an already parsed preference object. A JSON parser that rejects
/// duplicate keys should be used upstream if duplicate detection is needed.
pub fn Audit::push_json(
  self : Audit,
  value : Json,
  line~ : Int32,
  eval~ : Bool = false,
) -> Unit {
  self.consume(self.begin_row(line, eval), value)
}

///|
fn Audit::consume(self : Audit, pos : Location, value : Json) -> Unit {
  guard value is Object(fields) else {
    self.record(pos, "INVALID_RECORD", None)
    return
  }
  match (fields.get("prompt"), fields.get("chosen"), fields.get("rejected")) {
    (Some(String(p)), Some(String(a)), Some(String(b))) =>
      self.check_fields(pos, p, a, b)
    (Some(Array(p)), Some(Array(a)), Some(Array(b))) =>
      self.check_chat(pos, Some(p), a, b)
    (None, Some(Array(a)), Some(Array(b))) => self.check_chat(pos, None, a, b)
    _ => self.record(pos, "INVALID_RECORD", None)
  }
}

///|
/// Return a snapshot independent of subsequent updates to the scanner.
pub fn Audit::report(self : Audit) -> Report {
  let summary : Summary = {
    train_rows: self.train_rows,
    eval_rows: self.eval_rows,
    valid_rows: self.train_rows + self.eval_rows - self.errors,
    errors: self.errors,
    warnings: self.warnings,
    truncated: self.warnings + self.errors > self.limit,
  }
  {
    schema_version: 1,
    summary,
    issues: self.issues.copy(),
    counts: self.counts.copy(),
  }
}
