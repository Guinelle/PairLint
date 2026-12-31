///|
/// Exhaust a small alphabet of inputs. Include both answer directions, an
/// alternate answer for the same prompt, and a malformed row. Moving the
/// split across every position also exercises an empty train or eval file.
fn sample(word : Int32, split : Int32, limit : Int32) -> @pairlint.Report {
  let scan = @pairlint.Audit(limit~)
  let mut rest = word
  for i in 0..<4 {
    let eval = i >= split
    let line = if eval { 2 * (i - split) + 1 } else { 3 * i + 2 }
    match rest % 4 {
      0 => scan.push_pair(prompt="p", chosen="A", rejected="B", line~, eval~)
      1 => scan.push_pair(prompt="p", chosen="B", rejected="A", line~, eval~)
      2 => scan.push_pair(prompt="p", chosen="A", rejected="C", line~, eval~)
      _ => scan.push("{", line~, eval~)
    }
    rest = rest / 4
  }
  scan.report()
}

///|
test "every report prefix preserves counts, order and source links across split boundaries" {
  for word in 0..<256 {
    for split in 0..<5 {
      let full = sample(word, split, 4)
      let n = full.issues.length()
      for limit in 0..<(n + 1) {
        let r = sample(word, split, limit)
        let raw = r.as_json()
        assert_eq(@report.verify(raw), "", msg=raw)
        assert_eq(r.counts, full.counts)
        assert_eq(r.failed(), full.failed())
        assert_eq(r.failed(strict=true), full.failed(strict=true))
        assert_eq(r.summary.truncated, limit < n)
        assert_eq(r.issues.length(), limit)
        for i, issue in r.issues {
          assert_eq(Json::Json(issue), Json::Json(full.issues[i]))
        }
      }
    }
  }
}

///|
test "a hidden diagnostic cannot occupy an earlier source position" {
  let reserved =
    #|{"schema_version":1,"summary":{"train_rows":4,"eval_rows":0,"errors":1,"warnings":2,"valid_rows":3,"truncated":true},
    #|"counts":{"DUPLICATE_PAIR":2,"INVALID_JSON":1},"issues":[
    #|{"code":"DUPLICATE_PAIR","severity":"warning","split":"train","line":3,"related":{"split":"train","line":1}},
    #|{"code":"DUPLICATE_PAIR","severity":"warning","split":"train","line":4,"related":{"split":"train","line":1}}]}
  // Reusing the same original leaves a fourth record for the hidden error.
  reject_change(reserved, "\"line\":1}}]", "\"line\":2}}]")
}

///|
test "even individually valid counts must fit in the reporting range" {
  let edge =
    #|{"schema_version":1,"summary":{"train_rows":2147483647,"eval_rows":0,"valid_rows":2147483647,"errors":0,"warnings":0,"truncated":false},"counts":{},"issues":[]}
  reject_change(edge, "\"eval_rows\":0", "\"eval_rows\":1")
  for token in ["1e0", "1.0", "0.999999999999999999999"] {
    reject_change(edge, "\"schema_version\":1", "\"schema_version\":" + token)
  }
}

///|
test "sparse source numbers and a single prior eval warning can supply later evidence" {
  let a = @pairlint.Audit()
  a.push_pair(prompt="p", chosen="A", rejected="B", line=50)
  a.push_pair(prompt="p", chosen="B", rejected="C", line=8, eval=true)
  a.push_pair(prompt="p", chosen="C", rejected="B", line=17, eval=true)
  a.push_pair(prompt="p", chosen="C", rejected="B", line=200, eval=true)
  let r = a.report()
  assert_eq(r.issues[0].code, "SHARED_PROMPT")
  assert_eq(r.issues[1].code, "REVERSED_PAIR")
  assert_eq(r.issues[1].related.unwrap().line, 8)
  assert_eq(r.issues[2].code, "DUPLICATE_PAIR")
  assert_eq(r.issues[2].related.unwrap().line, 17)
  assert_eq(@report.verify(r.as_json()), "")
}
