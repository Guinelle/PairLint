///|
let usage =
  #|PairLint 0.2.0  |  Offline DPO preference data checks
  #|
  #|pairlint check TRAIN [--eval EVAL] [--strict | --fail-on CODE ...] [--limit N]
  #|               [--json] [--out NEW_REPORT.json]
  #|
  #|pairlint verify REPORT.json
  #|Verify a saved v1 report without the original data (64 MiB maximum).
  #|Exit 0 = consistent report, 1 = invalid report, 2 = usage or I/O error.
  #|
  #|Reads UTF-8 JSONL text pairs or conversational preferences.
  #|Use prompt + chosen/rejected, or two transcripts sharing their history.
  #|Message paths use zero-based indices. File lines start at 1.
  #|Use a JSONL path or - for standard input. Only one split can read stdin.
  #|--eval FILE   compare validation pairs with the training split
  #|--strict      warnings also fail the check
  #|--fail-on CODE  also fail on this warning (repeat for multiple codes)
  #|              DUPLICATE_PAIR, CROSS_SPLIT_PAIR, REVERSED_PAIR, SHARED_PROMPT
  #|--limit N     retain first N details (default 1000, 0 = summary only)
  #|--json        print JSON to stdout instead of text
  #|--out FILE    create a new JSON report, never replace an existing file
  #|
  #|check exits 0 = passed, 1 = findings, 2 = argument, encoding or I/O error.
  #|No uploads, no changes to the input files.
  #|

///|
priv struct Options {
  train : String
  eval : String?
  out : String?
  strict : Bool
  fail_on : Array[String]
  json : Bool
  limit : Int32
}

///|
fn valid_input(path : String) -> Bool {
  path == "-" || (!path.is_empty() && !path.has_prefix("-"))
}

///|
fn options(args : ArrayView[String]) -> Options? {
  guard args is ["check", train, .. rest] else { return None }
  if !valid_input(train) {
    return None
  }
  let mut eval = None
  let mut out = None
  let mut json = false
  let mut strict = false
  let fail_on : Array[String] = []
  let mut limit : Int32? = None
  for tail = rest {
    match tail {
      [] => break
      ["--eval", path, .. next] if eval is None &&
        valid_input(path) &&
        !(path == "-" && train == "-") => {
        eval = Some(path)
        continue next
      }
      ["--out", path, .. next] if out is None &&
        !path.has_prefix("-") &&
        !path.is_empty() => {
        out = Some(path)
        continue next
      }
      ["--strict", .. next] if !strict && fail_on.is_empty() => {
        strict = true
        continue next
      }
      ["--fail-on", code, .. next] if !strict => {
        match code {
          "DUPLICATE_PAIR"
          | "CROSS_SPLIT_PAIR"
          | "REVERSED_PAIR"
          | "SHARED_PROMPT" => fail_on.push(code)
          _ => return None
        }
        continue next
      }
      ["--json", .. next] if !json => {
        json = true
        continue next
      }
      ["--limit", raw, .. next] if limit is None => {
        if raw.is_empty() || !raw.trim(chars="0123456789").is_empty() {
          return None
        }
        let n = @string.parse_int(raw, radix=10) catch { _ => return None }
        if n < 0 {
          return None
        }
        limit = Some(n)
        continue next
      }
      _ => return None
    }
  }
  Some({
    train,
    eval,
    out,
    strict,
    fail_on,
    json,
    limit: limit.unwrap_or(1000),
  })
}

///|
async fn scan(scanner : @audit.Audit, path : String, eval~ : Bool) -> Unit {
  let file = if path == "-" {
    None
  } else {
    Some(@fs.open(path, mode=ReadOnly))
  }
  defer (if file is Some(f) { f.close() })
  let mut n = 0
  while true {
    let line = match file {
      Some(f) => f.text.read_line()
      None => @stdio.stdin.text.read_line()
    }
    guard line is Some(text) else { break }
    n += 1
    scanner.push(text, line=n, eval~)
  }
}

///|
fn render(report : @audit.Report, failed : Bool) -> String {
  let s = report.summary
  let buf = StringBuilder()
  let status = if failed { "FAIL" } else { "PASS" }
  buf.write_string(
    "PairLint  \{status}  |  train \{s.train_rows}  eval \{s.eval_rows}  valid \{s.valid_rows}\n",
  )
  buf.write_string("\{s.errors} error(s)  \{s.warnings} warning(s)\n")
  for i in report.issues {
    buf.write_string("\{i.severity}  \{i.code}  \{i.split}:\{i.line}")
    if i.at is Some(path) {
      buf.write_string("  at \{path}")
    }
    if i.related is Some(r) {
      buf.write_string("  <->  \{r.split}:\{r.line}")
    }
    buf.write_string("\n")
  }
  if s.truncated {
    buf.write_string("Details limited. Counts include every nonblank record.\n")
    let codes = report.counts.keys().to_array()
    codes.sort_by(String::lexical_compare)
    for code in codes {
      buf.write_string("  \{code}  \{report.counts[code]}\n")
    }
  }
  buf.to_string()
}

///|
async fn stop(message : String) -> Unit {
  @stdio.stderr.text.write("pairlint: " + message + "\n")
  @env.exit(2)
}

///|
/// Unlike check, verify answers only whether a saved report is consistent.
/// A well-formed report describing bad training data is still a valid report.
async fn verify_file(path : String) -> Unit {
  let file = @fs.open(path, mode=ReadOnly) catch {
    _ => {
      stop("cannot access report")
      return
    }
  }
  defer file.close()
  if file.kind() != Regular {
    stop("expected a regular report file")
    return
  }
  // Size and read refer to one handle. A concurrent append must not turn
  // this into an unbounded read or allow verification of just a prefix.
  let size = file.size() catch {
    _ => {
      stop("cannot determine report size")
      return
    }
  }
  if size > 67108864L {
    stop("report exceeds 64 MiB")
    return
  }
  let raw = try {
    let bytes = file.read_exactly(size.to_int())
    if file.peek() is Some(_) {
      stop("report changed during verification")
      return
    }
    @utf8.decode(bytes)
  } catch {
    _ => {
      stop("cannot read report as UTF-8")
      return
    }
  }
  let problem = @report.verify(raw)
  if problem == "" {
    @stdio.stdout.text.write("PairLint  VALID  |  report schema 1\n")
  } else {
    @stdio.stderr.text.write("PairLint  INVALID  |  \{problem}\n")
    @env.exit(1)
  }
}

///|
async fn main {
  let args = @env.args()[1:]
  if args is ["--help"] ||
    args is ["-h"] ||
    args is ["check", "--help"] ||
    args is ["verify", "--help"] {
    @stdio.stdout.text.write(usage)
    return
  }
  if args is ["--version"] {
    @stdio.stdout.text.write("pairlint 0.2.0\n")
    return
  }
  if args is ["verify", path] && path != "-" && valid_input(path) {
    verify_file(path)
    return
  }
  guard options(args) is Some(opt) else {
    stop("invalid arguments\n" + usage)
    return
  }
  let scanner = @audit.Audit(limit=opt.limit)
  scan(scanner, opt.train, eval=false) catch {
    _ => {
      stop("cannot read train input as UTF-8")
      return
    }
  }
  if opt.eval is Some(path) {
    scan(scanner, path, eval=true) catch {
      _ => {
        stop("cannot read eval input as UTF-8")
        return
      }
    }
  }
  let report = scanner.report()
  // The retained issues may be empty. Only full-scan totals can drive a gate.
  let failed = report.failed(strict=opt.strict) ||
    opt.fail_on.any(fn(code) { report.counts.get_or_default(code, 0) > 0 })
  let raw = if opt.json || opt.out is Some(_) {
    report.as_json() + "\n"
  } else {
    ""
  }
  if opt.out is Some(path) {
    @fs.write_text(path, raw, create_mode=CreateNew, permission=0o600) catch {
      _ => {
        stop("cannot create report; choose a new writable path")
        return
      }
    }
  }
  @stdio.stdout.text.write(if opt.json { raw } else { render(report, failed) })
  if failed {
    @env.exit(1)
  }
}
