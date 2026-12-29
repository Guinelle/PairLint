///|
/// Text-only chat preferences, with explicit or shared implicit history.
/// Errors carry only fixed field names and zero-based message positions.
priv suberror ChatError {
  BadMessage(String)
  BadTurn(String)
  DifferentHistory(String)
}

///|
priv enum Segment {
  Prompt
  Answer
  Transcript
}

///|
/// Return fresh role/content tuples. Neither JSON object order nor incidental
/// metadata is part of a conversational key. No caller-owned arrays are stored.
fn read_messages(
  items : Array[Json],
  field : String,
  segment : Segment,
) -> Array[(String, String)] raise ChatError {
  if items.is_empty() || (segment is Answer && items.length() != 1) {
    raise BadTurn(field)
  }
  let messages = []
  let mut expected = if segment is Answer { "assistant" } else { "user" }
  for i, item in items {
    guard item is Object(fields) else { raise BadMessage("\{field}[\{i}]") }
    guard fields.get("role") is Some(String(role)) &&
      (role == "user" || role == "assistant" || role == "system") else {
      raise BadMessage("\{field}[\{i}].role")
    }
    // A reply may be meaningful only because it invokes a tool. Never
    // silently reduce such a structured reply to its visible text.
    match fields.get("tool_calls") {
      None | Some(Null) | Some(Array([])) => ()
      _ => raise BadMessage("\{field}[\{i}].tool_calls")
    }
    match fields.get("function_call") {
      None | Some(Null) => ()
      _ => raise BadMessage("\{field}[\{i}].function_call")
    }
    guard fields.get("content") is Some(String(content)) && !blank_text(content) else {
      raise BadMessage("\{field}[\{i}].content")
    }
    if role == "system" {
      if i != 0 || segment is Answer {
        raise BadTurn("\{field}[\{i}].role")
      }
    } else {
      if role != expected {
        raise BadTurn("\{field}[\{i}].role")
      }
      expected = if role == "user" { "assistant" } else { "user" }
    }
    messages.push((role, content))
  }
  let last = messages[messages.length() - 1].0
  if segment is Prompt {
    if last != "user" {
      raise BadTurn(field)
    }
  } else if last != "assistant" {
    raise BadTurn(field)
  }
  messages
}

///|
fn chat_parts(
  prompt : Array[Json]?,
  chosen : Array[Json],
  rejected : Array[Json],
) -> (PromptKey, String, String) raise ChatError {
  if prompt is Some(items) {
    let history = read_messages(items, "prompt", Prompt)
    let yes = read_messages(chosen, "chosen", Answer)
    let no = read_messages(rejected, "rejected", Answer)
    return (Conversation(history), yes[0].1, no[0].1)
  }
  // A transcript ends in exactly one final assistant reply. Compare all
  // earlier messages, including system instructions, before indexing anything.
  let yes = read_messages(chosen, "chosen", Transcript)
  let no = read_messages(rejected, "rejected", Transcript)
  let a = yes.pop().unwrap().1
  let b = no.pop().unwrap().1
  let shared = if yes.length() < no.length() {
    yes.length()
  } else {
    no.length()
  }
  for i in 0..<shared {
    if yes[i] != no[i] {
      raise DifferentHistory("rejected[\{i}]")
    }
  }
  if yes.length() != no.length() {
    raise DifferentHistory("rejected[\{shared}]")
  }
  (Conversation(yes), a, b)
}

///|
fn Audit::check_chat(
  self : Audit,
  pos : Location,
  prompt : Array[Json]?,
  chosen : Array[Json],
  rejected : Array[Json],
) -> Unit {
  let (key, a, b) = chat_parts(prompt, chosen, rejected) catch {
    BadMessage(at) => return self.record(pos, "INVALID_MESSAGE", None, at~)
    BadTurn(at) => return self.record(pos, "INVALID_TURN", None, at~)
    DifferentHistory(at) =>
      return self.record(pos, "CONTEXT_MISMATCH", None, at~)
  }
  if a == b {
    self.record(pos, "IDENTICAL_ANSWERS", None)
  } else {
    self.compare_pair(pos, key, a, b)
  }
}
