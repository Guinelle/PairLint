"""Bundle the local MoonBit JS release and the report viewer; no npm or network."""
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('output', nargs='?', type=Path, default=ROOT/'_build'/'PairLint.html')
args = parser.parse_args()
js = (ROOT/'_build/js/release/build/browser/browser.js').read_text(encoding='utf-8')
template = (ROOT/'viewer.html').read_text(encoding='utf-8')
marker = '<!-- PAIRLINT_ENGINE -->'
if template.count(marker) != 1 or 'exports.audit_text' not in js or '</script' in js.lower():
    raise SystemExit('Check the template marker and MoonBit CommonJS export.')
source = '<script>\n(() => {\nconst exports = {};\n' + js + '\nwindow.pairlintAudit=exports.audit_text;\n})();\n</script>'
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(template.replace(marker, source), encoding='utf-8', newline='\n')
print('Offline HTML:',args.output.name, args.output.stat().st_size,'bytes')
