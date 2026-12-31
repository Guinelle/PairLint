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
required = ('exports.audit_text', 'exports.verify_report')
if template.count(marker) != 1 or not all(name in js for name in required) or '</script' in js.lower():
    raise SystemExit('Check the template marker and MoonBit CommonJS export.')

def demo_files(prefix):
    samples = [(ROOT/'examples'/f'{prefix}{split}.jsonl').read_text('utf-8')
               for split in ('train', 'eval')]
    return json.dumps(samples, ensure_ascii=True).replace('<', '\\u003c')

source = ('<script>\n(() => {\nconst exports = {};\n' + js +
          '\nwindow.pairlintAudit=exports.audit_text;\nwindow.pairlintVerify=exports.verify_report;\n' +
          'window.pairlintDemo=()=>exports.audit_text(...' + demo_files('') + ');\n' +
          'window.pairlintChatDemo=()=>exports.audit_text(...' + demo_files('chat-') + ');\n})();\n</script>')
notices = [ROOT/'LICENSE', *sorted((ROOT/'licenses').glob('*'))]
licenses = '\n\n'.join(file.name + '\n' + file.read_text('utf-8') for file in notices)
template = template.replace('</body>', '<template id="licenses"><pre>' + escape(licenses) + '</pre></template></body>')
template = template.replace('train : 3', '11 条样本').replace('eval : 2', '8 条样本')
template = template.replace('查看示例报告', '纯文本示例')
template = template.replace('首次使用？先看一份示例', '选择示例，试运行检查')
template = template.replace('两个回答完全相同<code>', '纯文本 · 重复与偏好反转<code>')
template = template.replace('跨集重复样本<code>', '多轮对话 · 上下文与角色<code>')
template = template.replace('偏好数据检查报告</title>', '离线偏好数据检查</title>')
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(template.replace(marker, source), encoding='utf-8', newline='\n')
print('Offline HTML:',args.output.name, args.output.stat().st_size,'bytes')
