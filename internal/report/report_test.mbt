///|
/// A real scan exercises the wire format and its order, including warnings
/// that later become sources. Gaps between physical line numbers are legal.
fn mixed_report(limit : Int32) -> @pairlint.Report {
  let a = @pairlint.Audit(limit~)
  a.push_pair(prompt="q", chosen="a", rejected="b", line=2)
  a.push_pair(prompt="q", chosen="b", rejected="a", line=4)
  a.push_pair(prompt="q", chosen="b", rejected="a", line=5)
  a.push_pair(prompt="p", chosen="", rejected="x", line=6)
  a.push_pair(prompt="p", chosen="x", rejected="x", line=7)
  a.push("{", line=9)
  a.push("[]", line=10)
  a.push(
    (
      #|{"prompt":[{"role":"user"}],"chosen":[],"rejected":[]}
    ),
    line=11,
  )
  a.push(
    (
      #|{"prompt":[],"chosen":[],"rejected":[]}
    ),
    line=12,
  )
  a.push(
    (
      #|{"chosen":[{"role":"user","content":"q"},{"role":"assistant","content":"a"}],"rejected":[{"role":"user","content":"p"},{"role":"assistant","content":"b"}]}
    ),
    line=14,
  )
  a.push_pair(prompt="q", chosen="a", rejected="b", line=1, eval=true)
  a.push_pair(prompt="q", chosen="b", rejected="a", line=2, eval=true)
  a.push_pair(prompt="q", chosen="b", rejected="a", line=3, eval=true)
  a.push_pair(prompt="q", chosen="c", rejected="d", line=4, eval=true)
  a.push_pair(prompt="q", chosen="d", rejected="c", line=5, eval=true)
  a.report()
}

///|
test "every prefix of a scan with all eleven rules can be imported" {
  let full = mixed_report(100)
  assert_eq(full.counts.length(), 11)
  let n = full.issues.length()
  for limit in 0..<(n + 1) {
    let r = mixed_report(limit)
    assert_eq(r.summary.truncated, limit < n)
    assert_eq(r.issues.length(), limit)
    assert_eq(@report.verify(r.as_json()), "")
  }
}

///|
/// Keep a positive control for each mutation so a stale fixture fails loudly.
fn reject_change(
  raw : String,
  old : String,
  replacement : String,
) -> Unit raise {
  assert_eq(@report.verify(raw), "")
  let altered = raw.replace(old~, new=replacement)
  assert_true(altered != raw, msg=old)
  assert_true(@report.verify(altered) != "", msg=altered)
}

///|
let empty_report =
  #|{"schema_version":1,"summary":{"train_rows":0,"eval_rows":0,"valid_rows":0,"errors":0,"warnings":0,"truncated":false},"counts":{},"issues":[]}

///|
test "accept one initial BOM but no second JSON value or duplicate keys" {
  assert_eq(@report.verify("\uFEFF" + empty_report), "")
  for
    bad in [
      "",
      "null",
      "[]",
      "\uFEFF\uFEFF" + empty_report,
      empty_report + "{}",
    ] {
    assert_true(@report.verify(bad) != "")
  }
  reject_change(
    empty_report, "\"schema_version\":1", "\"schema_version\":2,\"schema_version\":1",
  )
  reject_change(empty_report, "\"errors\":0", "\"errors\":4,\"\\u0065rrors\":0")
  reject_change(empty_report, "{}", "{\"UNKNOWN_RULE\":0}")
  reject_change(empty_report, "{}", "[]")
  reject_change(empty_report, "false", "true")
}

///|
test "a fractional count must not become an integer through floating point rounding" {
  let raw =
    #|{"schema_version":1,"summary":{"train_rows":1,"eval_rows":0,"valid_rows":0,"errors":1,"warnings":0,"truncated":true},"counts":{"INVALID_JSON":1},"issues":[]}
  for
    invalid in [
      "1.00000000000000001", "-1", "2147483648", "4294967297", "\"1\"", "true", "null",
    ] {
    reject_change(raw, "\"INVALID_JSON\":1", "\"INVALID_JSON\":" + invalid)
  }
  reject_change(raw, "INVALID_JSON", "DUPLICATE_PAIR")
  reject_change(raw, "\"valid_rows\":0", "\"valid_rows\":1")
  reject_change(raw, "\"train_rows\":1", "\"train_rows\":2147483648")
}

///|
let message_report =
  #|{"schema_version":1,"summary":{"train_rows":1,"eval_rows":0,"valid_rows":0,"errors":1,"warnings":0,"truncated":false},"counts":{"INVALID_MESSAGE":1},"issues":[{"code":"INVALID_MESSAGE","severity":"error","split":"train","line":2,"related":null,"at":"prompt[0].content"}]}

///|
test "message paths are structural and bounded by the signed line index type" {
  for
    path in [
      "prompt[0]", "chosen[4].role", "rejected[1].tool_calls", "chosen[0].function_call",
    ] {
    let ok = message_report.replace(old="prompt[0].content", new=path)
    assert_eq(@report.verify(ok), "")
  }
  for
    path in [
      "prompt.role", "prompt[01]", "prompt[-1]", "prompt[2147483648]", "prompt[1].content\\n",
      "chosen[0].private",
    ] {
    reject_change(message_report, "prompt[0].content", path)
  }
  reject_change(message_report, ",\"at\":\"prompt[0].content\"", "")
  reject_change(message_report, "\"line\":2", "\"line\":0")
  reject_change(message_report, "\"line\":2", "\"line\":2147483648")
  reject_change(message_report, "null", "{\"split\":\"train\",\"line\":1}")
}

///|
test "a turn, a context mismatch and a plain field error use different paths" {
  let turn = message_report
    .replace_all(old="INVALID_MESSAGE", new="INVALID_TURN")
    .replace(old="prompt[0].content", new="prompt")
  reject_change(turn, "\"at\":\"prompt\"", "\"at\":\"prompt[0].content\"")
  let role = turn.replace(
    old="\"at\":\"prompt\"",
    new="\"at\":\"chosen[0].role\"",
  )
  reject_change(role, "chosen[0].role", "chosen[0]")
  let mismatch = message_report
    .replace_all(old="INVALID_MESSAGE", new="CONTEXT_MISMATCH")
    .replace(old="prompt[0].content", new="rejected[1]")
  for path in ["chosen[1]", "prompt[0]", "rejected[1].role"] {
    reject_change(mismatch, "rejected[1]", path)
  }
  assert_true(
    @report.verify(
      message_report.replace_all(old="INVALID_MESSAGE", new="EMPTY_FIELD"),
    ) !=
    "",
  )
}

///|
let linked_report =
  #|{"schema_version":1,"summary":{"train_rows":3,"eval_rows":1,"valid_rows":3,"errors":1,"warnings":2,"truncated":false},
  #|"counts":{"INVALID_JSON":1,"DUPLICATE_PAIR":1,"CROSS_SPLIT_PAIR":1},"issues":[
  #|{"code":"INVALID_JSON","severity":"error","split":"train","line":2,"related":null},
  #|{"code":"DUPLICATE_PAIR","severity":"warning","split":"train","line":8,"related":{"split":"train","line":1}},
  #|{"code":"CROSS_SPLIT_PAIR","severity":"warning","split":"eval","line":4,"related":{"split":"train","line":1}}]}

///|
test "a source must be an earlier indexed row in the correct split" {
  // Error row, self reference, future reference and cross-split duplicate.
  for line in ["2", "8", "9"] {
    reject_change(linked_report, "\"line\":1", "\"line\":" + line)
  }
  reject_change(linked_report, "\"line\":8", "\"line\":2")
  reject_change(linked_report, "\"line\":8", "\"line\":1")
  reject_change(linked_report, "\"train\",\"line\":1", "\"eval\",\"line\":1")
  reject_change(linked_report, "\"line\":1}}]", "\"line\":8}}]")
  reject_change(linked_report, "\"line\":1}}]", "\"line\":3}}]")
  reject_change(
    linked_report, "\"severity\":\"warning\"", "\"severity\":\"error\"",
  )
  reject_change(linked_report, "\"DUPLICATE_PAIR\":1", "\"REVERSED_PAIR\":1")
}

///|
test "truncation cannot borrow a source from an invalid train record or a past split" {
  let partial =
    #|{"schema_version":1,"summary":{"train_rows":2,"eval_rows":1,"valid_rows":2,"errors":1,"warnings":1,"truncated":true},
    #|"counts":{"INVALID_RECORD":1,"CROSS_SPLIT_PAIR":1},
    #|"issues":[{"code":"INVALID_RECORD","severity":"error","split":"train","line":1,"related":null}]}
  for rule in ["CROSS_SPLIT_PAIR", "SHARED_PROMPT"] {
    let raw = partial.replace(old="CROSS_SPLIT_PAIR", new=rule)
    reject_change(
      raw, "\"train_rows\":2,\"eval_rows\":1", "\"train_rows\":1,\"eval_rows\":2",
    )
    reject_change(raw, "\"split\":\"train\"", "\"split\":\"eval\"")
    reject_change(raw, "\"truncated\":true", "\"truncated\":false")
  }
}

///|
test "hidden exact matches need distinct training pairs but shared prompts may reuse one" {
  let hidden =
    #|{"schema_version":1,"summary":{"train_rows":1,"eval_rows":2,"valid_rows":3,"errors":0,"warnings":2,"truncated":true},"counts":{"SHARED_PROMPT":2},"issues":[]}
  reject_change(hidden, "SHARED_PROMPT", "CROSS_SPLIT_PAIR")
  let with_error =
    #|{"schema_version":1,"summary":{"train_rows":2,"eval_rows":2,"valid_rows":3,"errors":1,"warnings":2,"truncated":true},"counts":{"INVALID_JSON":1,"SHARED_PROMPT":2},"issues":[]}
  reject_change(with_error, "SHARED_PROMPT", "CROSS_SPLIT_PAIR")
}

///|
test "duplicate training rows cannot provide another distinct cross-split source" {
  let partial =
    #|{"schema_version":1,"summary":{"train_rows":2,"eval_rows":2,"valid_rows":4,"errors":0,"warnings":3,"truncated":true},
    #|"counts":{"DUPLICATE_PAIR":1,"SHARED_PROMPT":2},
    #|"issues":[{"code":"DUPLICATE_PAIR","severity":"warning","split":"train","line":2,"related":{"split":"train","line":1}}]}
  reject_change(partial, "SHARED_PROMPT", "CROSS_SPLIT_PAIR")
}

///|
test "a second exact match of the same source must be an eval duplicate" {
  let partial =
    #|{"schema_version":1,"summary":{"train_rows":2,"eval_rows":2,"valid_rows":4,"errors":0,"warnings":2,"truncated":false},
    #|"counts":{"CROSS_SPLIT_PAIR":2},"issues":[
    #|{"code":"CROSS_SPLIT_PAIR","severity":"warning","split":"eval","line":1,"related":{"split":"train","line":1}},
    #|{"code":"CROSS_SPLIT_PAIR","severity":"warning","split":"eval","line":2,"related":{"split":"train","line":2}}]}
  reject_change(partial, "\"line\":2}}]", "\"line\":1}}]")
}
