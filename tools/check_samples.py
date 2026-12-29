"""Exercise exactly the fixtures shipped to users, including CLI exit codes."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "_build/native/release/build/cmd/pairlint/pairlint.exe"
JS = ROOT / "_build/js/release/build/browser/browser.js"
SAMPLES = ROOT / "examples"


def native(status, *args):
    run = subprocess.run([EXE, "check", *args], capture_output=True, timeout=20)
    if run.returncode != status:
        raise RuntimeError(f"Expected {status}, got {run.returncode}: {run.stderr[:250]!r}")
    return run.stdout.decode("utf-8")


def web(train, evaluation):
    js = """
const fs = require('fs');
const [engine, a, b] = process.argv.slice(1);
process.stdout.write(require(engine).audit_text(fs.readFileSync(a, 'utf8'), fs.readFileSync(b, 'utf8')));
"""
    return json.loads(subprocess.check_output(
        ["node", "-e", js, JS, train, evaluation], timeout=20))


def verify(prefix):
    train = SAMPLES / f"{prefix}train.jsonl"
    evaluation = SAMPLES / f"{prefix}eval.jsonl"
    expected = json.loads((SAMPLES / f"{prefix}report.json").read_text("utf-8"))
    inputs = (train, "--eval", evaluation)
    cli = json.loads(native(1, *inputs, "--json"))
    if cli != expected or web(train, evaluation) != expected:
        raise AssertionError(f"{train.name}: CLI or JS output differs from the example")
    rendered = native(1, *inputs)
    for issue in expected["issues"]:
        if "at" in issue and "  at " + issue["at"] not in rendered:
            raise AssertionError(f"Missing source path for {issue['code']}")
    summary_only = json.loads(native(1, *inputs, "--json", "--limit", "0"))
    expected["issues"] = []
    expected["summary"]["truncated"] = True
    if summary_only != expected:
        raise AssertionError(f"{train.name}: --limit 0 changed counts or retained details")


if __name__ == "__main__":
    native(0, SAMPLES / "clean.jsonl", "--strict")
    verify("")
    verify("chat-")
    print("Clean input passes. Native and JS reproduce both reports and CLI paths.")
