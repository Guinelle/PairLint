///|
/// Codes are kept separate from the UI's localized labels. An unknown code
/// cannot contribute even a zero count to a v1 report.
fn severity(code : String) -> String {
  match code {
    "INVALID_JSON"
    | "INVALID_RECORD"
    | "EMPTY_FIELD"
    | "IDENTICAL_ANSWERS"
    | "INVALID_MESSAGE"
    | "INVALID_TURN"
    | "CONTEXT_MISMATCH" => "error"
    "DUPLICATE_PAIR" | "CROSS_SPLIT_PAIR" | "REVERSED_PAIR" | "SHARED_PROMPT" =>
      "warning"
    _ => ""
  }
}

///|
/// Check the token, not a rounded Double. Both backends must reject a
/// fractional count that would round to 1, or an overflowing line number.
fn natural(digits : StringView) -> Int32? {
  if digits.is_empty() ||
    digits.length() > 10 ||
    (digits.length() > 1 && digits.has_prefix("0")) ||
    !digits.trim(chars="0123456789").is_empty() {
    return None
  }
  let value = @string.parse_int(digits, radix=10) catch { _ => return None }
  Some(value)
}

///|
fn number(value : Json?) -> Int32? {
  guard value is Some(Number(_, repr=Some(token))) else { return None }
  natural(token)
}

///|
/// Accept exactly the structural paths emitted by chat.mbt. In particular,
/// a property cannot appear without an index, and a context mismatch points
/// to a whole message on the rejected side.
fn valid_field(code : String, at : Json?) -> Bool {
  match code {
    "INVALID_MESSAGE" | "INVALID_TURN" | "CONTEXT_MISMATCH" => ()
    _ => return at is None
  }
  guard at is Some(String(path)) else { return false }
  guard path.split_once("[") is Some((field, rest)) else {
    return code == "INVALID_TURN" &&
      (path == "prompt" || path == "chosen" || path == "rejected")
  }
  guard (field == "prompt" || field == "chosen" || field == "rejected") &&
    rest.split_once("]") is Some((index, property)) &&
    natural(index) is Some(_) else {
    return false
  }
  match code {
    "CONTEXT_MISMATCH" => field == "rejected" && property.is_empty()
    "INVALID_TURN" => property == ".role"
    _ =>
      property.is_empty() ||
      property == ".role" ||
      property == ".content" ||
      property == ".tool_calls" ||
      property == ".function_call"
  }
}

///|
priv struct Position {
  eval : Bool
  line : Int32
}

///|
fn position(fields : Map[String, Json]) -> Position? {
  guard fields.get("split") is Some(String(split)) &&
    (split == "train" || split == "eval") &&
    number(fields.get("line")) is Some(line) &&
    line > 0 else {
    return None
  }
  Some({ eval: split == "eval", line, })
}

///|
fn Position::before(self : Position, next : Position) -> Bool {
  if self.eval == next.eval {
    self.line < next.line
  } else {
    !self.eval
  }
}
