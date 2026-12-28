"""Run the JS build against the same reference cases as the native CLI."""
from pathlib import Path
import sys
import random
import json
import subprocess
from oracle_test import examples, reference, generated, SEED, RANDOM_CASES

base = Path(__file__).resolve().parents[1]
engine = base/'_build/js/release/build/browser/browser.js'
cases = [(name, train, evaluation or "") for name, train, evaluation, _ in examples()]
rng = random.Random(SEED)
for i in range(RANDOM_CASES):
    train = generated(rng, rng.randint(15, 80))
    evaluation = generated(rng, rng.randint(10, 70))
    rng.choice([None, 1, 9, 41])  # mirror the native test random stream
    cases.append((f'seed-{i}', train, evaluation))
js = """
const scan = require(process.argv[1]).audit_text;
const cases = JSON.parse(require('fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(cases.map(([,a,b])=>JSON.parse(scan(a,b)))));
"""
out = subprocess.run(['node','-e',js,str(engine)],input=json.dumps(cases).encode(),
                     stdout=subprocess.PIPE, check=True, timeout=90)
reports = json.loads(out.stdout)
assert len(reports)==len(cases)
for (name, train, evaluation), got in zip(cases,reports):
    want = reference(train, evaluation)
    if got != want:
        print('Mismatch:',name, file=sys.stderr)
        print(str(got)[:350], str(want)[:350],file=sys.stderr)
        sys.exit(1)
print(f'MoonBit JS and independent reference agree on {len(cases)} cases.')
