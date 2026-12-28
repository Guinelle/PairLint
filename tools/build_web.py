"""Bundle the local MoonBit JS release and the report viewer; no npm or network."""
from pathlib import Path
import argparse
import json
from html import escape

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('output', nargs='?', type=Path, default=ROOT/'_build'/'PairLint.html')
args = parser.parse_args()
js = (ROOT/'_build/js/release/build/browser/browser.js').read_text(encoding='utf-8')
template = (ROOT/'viewer.html').read_text(encoding='utf-8')
marker = '<!-- PAIRLINT_ENGINE -->'
if template.count(marker) != 1 or 'exports.audit_text' not in js or '</script' in js.lower():
    raise SystemExit('Check the template marker and MoonBit CommonJS export.')
samples = [(ROOT/'examples'/f'{split}.jsonl').read_text('utf-8') for split in ['train', 'eval']]
fixture = json.dumps(samples, ensure_ascii=True).replace('<', '\\u003c')
source = ('<script>\n(() => {\nconst exports = {};\n' + js +
          '\nwindow.pairlintAudit=exports.audit_text;\n' +
          'window.pairlintDemo=()=>exports.audit_text(...' + fixture + ');\n})();\n</script>')
notices = [ROOT/'LICENSE', *sorted((ROOT/'licenses').glob('*'))]
licenses = '\n\n'.join(file.name + '\n' + file.read_text('utf-8') for file in notices)
template = template.replace('</body>', '<template id="licenses"><pre>' + escape(licenses) + '</pre></template></body>')
template = template.replace('train : 3', 'train : 5').replace('eval : 2', 'eval : 1')
template = template.replace('查看示例报告', '运行示例检查')
template = template.replace('偏好数据检查报告</title>', '离线偏好数据检查</title>')
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(template.replace(marker, source), encoding='utf-8', newline='\n')
print('Offline HTML:',args.output.name, args.output.stat().st_size,'bytes')
