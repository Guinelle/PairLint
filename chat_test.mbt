///|
fn chat_message(role : String, body : String) -> Json {
  { "role": Json::string(role), "content": Json::string(body) }
}

///|
fn history(city : String) -> Array[Json] {
  [
    chat_message("system", "short answers"),
    chat_message("user", city),
    chat_message("assistant", "OK"),
    chat_message("user", "Country?"),
  ]
}

///|
fn explicit_chat(city : String) -> Json {
  {
    "prompt": Json::array(history(city)),
    "chosen": [chat_message("assistant", "France")],
    "rejected": [chat_message("assistant", "Belgium")],
  }
}

///|
fn transcript(city : String, answer : String) -> Json {
  let turns = history(city)
  turns.push(chat_message("assistant", answer))
  Json::array(turns)
}

///|
test "same full context across formats resolves to the original source" {
  let audit = @pairlint.Audit()
  audit.push_json(explicit_chat("Paris"), line=11)
  audit.push_json(
    {
      "chosen": transcript("Paris", "Belgium"),
      "rejected": transcript("Paris", "France"),
    },
    line=2,
    eval=true,
  )
  let r = audit.report()
  assert_eq(r.issues.length(), 1)
  assert_eq(r.issues[0].code, "REVERSED_PAIR")
  assert_eq(r.issues[0].line, 2)
  assert_eq(r.issues[0].related.unwrap().split, "train")
  assert_eq(r.issues[0].related.unwrap().line, 11)
  assert_true(r.issues[0].at is None)
}

///|
test "same last question with distinct user history or system instructions is not leakage" {
  let audit = @pairlint.Audit()
  audit.push_json(explicit_chat("Paris"), line=1)
  audit.push_json(explicit_chat("Brussels"), line=1, eval=true)
  let other = history("Paris")
  other[0] = chat_message("system", "Answer in English")
  audit.push_json(
    {
      "prompt": Json::array(other),
      "chosen": [chat_message("assistant", "France")],
      "rejected": [chat_message("assistant", "Belgium")],
    },
    line=2,
    eval=true,
  )
  assert_eq(audit.report().issues.length(), 0)
}

///|
test "missing content retains physical line, not the user's private message" {
  let audit = @pairlint.Audit()
  audit.push(" ", line=1)
  audit.push(
    (
      #|{"prompt":[{"role":"user","content":"PRIVATE-1"},{"role":"assistant"}],"chosen":[],"rejected":[]}
    ),
    line=2,
  )
  let r = audit.report()
  assert_eq(r.issues[0].code, "INVALID_MESSAGE")
  assert_eq(r.issues[0].line, 2)
  assert_eq(r.issues[0].at, Some("prompt[1].content"))
  assert_false(r.as_json().contains("PRIVATE-1"))
}

///|
test "a mismatch between full transcripts does not seed either index" {
  let audit = @pairlint.Audit()
  audit.push_json(
    {
      "chosen": transcript("Paris", "France"),
      "rejected": transcript("Brussels", "Belgium"),
    },
    line=17,
  )
  audit.push_json(explicit_chat("Paris"), line=1, eval=true)
  let r = audit.report()
  assert_eq(r.issues[0].code, "CONTEXT_MISMATCH")
  assert_eq(r.issues[0].at, Some("rejected[1]"))
  assert_eq(r.summary.warnings, 0)
  assert_eq(r.summary.valid_rows, 1)
}

///|
test "stray role, empty candidate and unknown role have different paths" {
  let audit = @pairlint.Audit()
  for
    n, entry in [
      (
        #|{"prompt":[{"role":"assistant","content":"a"}],"chosen":[],"rejected":[]}
      ),
      (
        #|{"prompt":[{"role":"user","content":"q"}],"chosen":[],"rejected":[]}
      ),
      (
        #|{"chosen":[{"role":"tool","content":"q"}],"rejected":[]}
      ),
    ] {
    audit.push(entry, line=n + 1)
  }
  let r = audit.report()
  assert_eq(r.counts.get("INVALID_TURN"), Some(2))
  assert_eq(r.issues[0].at, Some("prompt[0].role"))
  assert_eq(r.issues[1].at, Some("chosen"))
  assert_eq(r.issues[2].code, "INVALID_MESSAGE")
  assert_eq(r.issues[2].at, Some("chosen[0].role"))
}

///|
test "caller mutation cannot change an indexed transcript" {
  let audit = @pairlint.Audit()
  let original = history("Paris")
  audit.push_json(
    {
      "prompt": Json::array(original),
      "chosen": [chat_message("assistant", "France")],
      "rejected": [chat_message("assistant", "Belgium")],
    },
    line=7,
  )
  original[1] = chat_message("user", "Brussels")
  audit.push_json(explicit_chat("Paris"), line=8)
  assert_eq(audit.report().issues[0].code, "DUPLICATE_PAIR")
}

///|
test "an equal prompt string is not a conversation, even if it looks like JSON" {
  let audit = @pairlint.Audit()
  audit.push_pair(
    prompt=Json::array(history("Paris")).stringify(),
    chosen="France",
    rejected="Belgium",
    line=1,
  )
  audit.push_json(explicit_chat("Paris"), line=1, eval=true)
  assert_eq(audit.report().issues.length(), 0)
}

///|
test "truncation keeps all chat counts and issues remain private" {
  let audit = @pairlint.Audit(limit=0)
  audit.push_json(explicit_chat("PrivateCity"), line=1)
  audit.push_json(explicit_chat("PrivateCity"), line=2)
  audit.push_json({ "chosen": [], "rejected": [] }, line=3)
  let r = audit.report()
  assert_eq(r.summary.warnings, 1)
  assert_eq(r.summary.errors, 1)
  assert_eq(r.issues.length(), 0)
  assert_true(r.summary.truncated)
  assert_true(r.failed())
  assert_false(r.as_json().contains("PrivateCity"))
}

///|
test "unicode whitespace is empty but meaningful text retains its spacing" {
  let audit = @pairlint.Audit()
  audit.push_pair(prompt="q", chosen="\u{3000}\t", rejected="answer", line=1)
  audit.push_json(
    {
      "prompt": [chat_message("user", "\u{00a0}\u{2009}")],
      "chosen": [chat_message("assistant", "yes")],
      "rejected": [chat_message("assistant", "no")],
    },
    line=2,
  )
  audit.push_pair(prompt="q", chosen="\u{3000}x", rejected="x", line=3)
  let report = audit.report()
  assert_eq(report.summary.valid_rows, 1)
  assert_eq(report.issues[0].code, "EMPTY_FIELD")
  assert_eq(report.issues[1].code, "INVALID_MESSAGE")
  assert_eq(report.issues[1].at, Some("prompt[0].content"))
}

///|
test "tool invocations must not turn into identical text-only replies" {
  let audit = @pairlint.Audit()
  audit.push(
    (
      #|{"prompt":[{"role":"user","content":"q"}],"chosen":[{"role":"assistant","content":"checking","tool_calls":[{"id":"hidden-a"}]}],"rejected":[{"role":"assistant","content":"checking","tool_calls":[{"id":"hidden-b"}]}]}
    ),
    line=1,
  )
  audit.push(
    (
      #|{"chosen":[{"role":"user","content":"q"},{"role":"assistant","content":"OK","function_call":{"name":"hidden-c"}}],"rejected":[]}
    ),
    line=2,
  )
  audit.push(
    (
      #|{"prompt":[{"role":"user","content":"q"}],"chosen":[{"role":"assistant","content":"a","tool_calls":[]}],"rejected":[{"role":"assistant","content":"b","function_call":null}]}
    ),
    line=3,
  )
  let r = audit.report()
  assert_eq(r.summary.valid_rows, 1)
  assert_eq(r.counts.get("INVALID_MESSAGE"), Some(2))
  assert_eq(r.issues[0].at, Some("chosen[0].tool_calls"))
  assert_eq(r.issues[1].at, Some("chosen[1].function_call"))
  assert_false(r.as_json().contains("hidden-"))
}
