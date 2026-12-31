# PairLint

[中文说明](README.md)

PairLint checks DPO preference data before training. One MoonBit implementation powers a native CLI, a library and an offline HTML page. Reports point back to the original lines without copying prompts, answers or filenames.

## Run from source

Install [MoonBit](https://www.moonbitlang.com/download/) with `moonc` 1.0.0-rc3 or later. Run these commands at the repository root.

~~~sh
moon run examples/review --target native
moon run cmd/pairlint --target native -- check examples/clean.jsonl --strict
moon run cmd/pairlint --target native -- verify examples/chat-report.json
~~~

The [example](examples/review/main.mbt) prints `REVERSED_PAIR  eval:7  <->  train:18`. The question in evaluation row 6 refers to another city and does not trigger a finding. The next two commands check clean input and a saved report. Both exit 0.

## Try the offline app

Download `PairLint-windows-x64` from the Artifacts section of a [successful main push](https://github.com/Guinelle/PairLint/actions/workflows/check.yml?query=branch%3Amain) within 30 days. Sign in to GitHub for the download, or use the build instructions below. In the extracted archive, open `PairLint.html` and select **多轮对话示例**. To run the same check in PowerShell, use

~~~powershell
.\pairlint.exe check examples/chat-train.jsonl --eval examples/chat-eval.jsonl --json
~~~

Expect exit code 1 and [this report](examples/chat-report.json). The 8 records intentionally include two errors and three warnings. Training lines 1 and 2 ask the same final question about different cities. Line 3 reverses line 1's preference in the same context. Line 4 lacks `prompt[1].content`. File lines start at 1 and message indices at 0.

The browser accepts up to 20 MiB across both files. For larger inputs the CLI streams lines and keeps an index of unique text in memory. Use `--limit 0` for counts only. Errors return 1, as do warnings selected with `--fail-on REVERSED_PAIR` or all warnings with `--strict`. Invalid arguments and I/O failures return 2. By default a warning alone returns 0.

Use `pairlint verify report.json` to check v1 report consistency offline. It accepts UTF-8 files up to 64 MiB and exits 0 for a consistent report, 1 for invalid content and 2 for usage, size, encoding or I/O errors. It cannot verify the underlying data. The CLI and HTML importer share the same MoonBit verifier. The unbuilt `viewer.html` only previews a sample.

## Accepted UTF-8 JSONL

- Three strings named `prompt`, `chosen` and `rejected`.
- A message array in `prompt` plus two one-message assistant reply arrays.
- Two full transcripts in `chosen` and `rejected` with identical histories and one final assistant reply each. Omit `prompt`.

Each message has a role and nonblank text content. An optional system message precedes alternating user and assistant turns. Both chat formats compare the entire ordered role/content history. String prompts have a separate index. Source metadata is ignored. Tool calls are flagged as unsupported. The checker does not perform semantic matching, handle multimodal inputs or edit the data. See [TRL preference formats](https://huggingface.co/docs/trl/en/dataset_formats).

## Build from source

Install [MoonBit](https://www.moonbitlang.com/download/), Python 3 and Node.js. From the repository root run

~~~sh
moon test --target native
moon test --target js
moon build --target native --release
moon build --target js --release
python tools/build_web.py
python tools/check_samples.py
~~~

Open `_build/PairLint.html` locally.

## Use the library

The [published core](https://mooncakes.io/docs/Guinelle/pairlint) is version 0.2.0. The new CLI verifier and browser importer ship with the GitHub build. Run `moon add Guinelle/pairlint@0.2.0` in a MoonBit project and add `"Guinelle/pairlint"` to the import block in `moon.pkg`. Create a fresh `@pairlint.Audit()` for each run. Feed the training split first, then the evaluation split, using one-based physical line numbers. Pass a raw JSON line to `push`, a decoded object to `push_json` or a string triple to `push_pair`. Call `report()` to get a snapshot. See [the tested example](README.md#在-moonbit-中使用核心库), [the browser adapter](browser/browser.mbt) and [the conversation tests](chat_test.mbt).

[MIT](LICENSE) · [Third-party notices](licenses/) · Synthetic examples · AI-assisted development and testing.
