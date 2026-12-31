///|
/// Example for an annotation service. Training stores the conversation
/// separately, evaluation stores two entire transcripts. Both retain the
/// original file positions, even when the caller selects only a few rows.
fn review() -> @pairlint.Report {
  let audit = @pairlint.Audit()
  audit.push_json(
    {
      "prompt": [
        { "role": "user", "content": "Paris" },
        { "role": "assistant", "content": "A city" },
        { "role": "user", "content": "Which country?" },
      ],
      "chosen": [{ "role": "assistant", "content": "France" }],
      "rejected": [{ "role": "assistant", "content": "Belgium" }],
    },
    line=18,
  )
  // A different city makes the same final question a different prompt.
  // Only the second evaluation row reverses a known preference.
  for n, city in ["Brussels", "Paris"] {
    audit.push_json(
      {
        "chosen": transcript(city, "Belgium"),
        "rejected": transcript(city, "France"),
      },
      line=6 + n,
      eval=true,
    )
  }
  audit.report()
}

///|
fn transcript(city : String, answer : String) -> Json {
  [
    { "role": "user", "content": Json::string(city) },
    { "role": "assistant", "content": "A city" },
    { "role": "user", "content": "Which country?" },
    { "role": "assistant", "content": Json::string(answer) },
  ]
}

///|
fn main {
  let report = review()
  for finding in report.issues {
    let here = "\{finding.split}:\{finding.line}"
    match finding.related {
      Some(src) =>
        println("\{finding.code}  \{here}  <->  \{src.split}:\{src.line}")
      None => println("\{finding.code}  \{here}")
    }
  }
  println("errors=\{report.summary.errors} warnings=\{report.summary.warnings}")
  if report.failed(strict=true) {
    println("Review before training")
  }
}
