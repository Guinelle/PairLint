"""Optional integration test for the locally built HTML. Requires Playwright + Chromium."""
import argparse
import json
from pathlib import Path
from copy import deepcopy
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--browser', help='Local Chromium/Chrome executable path')
p.add_argument('--html', type=Path, default=root/'_build'/'PairLint.html')
p.add_argument('--screens', type=Path)
args = p.parse_args()
examples = root / 'examples'
expected = json.loads((examples/'report.json').read_text('utf-8'))

chat = json.loads((examples/'chat-report.json').read_text('utf-8'))

def test_chat(page, snapshot):
    """Check that synthetic and file-backed conversations follow the same path."""
    assert page.is_visible('#chatDemo')
    for source in ('demo', 'files', 'report'):
        if source == 'demo':
            page.click('#chatDemo')
        elif source == 'files':
            for split in ('train','eval'):
                page.set_input_files('#'+split+'File', examples/f'chat-{split}.jsonl')
            page.click('#run')
        else:
            page.set_input_files('#file', examples/'chat-report.json')
        page.wait_for_selector('#report')
        for name in ('errors','warnings'):
            assert page.text_content('#'+name) == str(chat['summary'][name])
        page.click('#totals summary')
        assert len(page.locator('#distribution b').all()) == 11
        assert sum(map(int,page.locator('#distribution b').all_text_contents())) == len(chat['issues'])
        page.click('#totals summary')
        for item in chat['issues']:
            if 'at' not in item:
                continue
            page.select_option('#rule', item['code'])
            assert page.text_content('#at') == item['at']
            assert item['at'] in page.inner_text('#items')
            if source == 'demo' and item['code'] == 'INVALID_MESSAGE':
                snapshot('chat')
                page.click('#reset')
                page.fill('#search', item['at'])
                page.locator('#code').filter(has_text=item['code']).wait_for()
                page.click('#reset')
        page.select_option('#rule', 'SHARED_PROMPT')
        assert not page.is_visible('#field') and page.text_content('#at') == ''
        if source == 'report':
            assert not page.is_visible('#download')
        else:
            with page.expect_download() as info:
                page.click('#download')
            assert json.loads(info.value.path().read_text('utf-8')) == chat
        page.click('#close')

def test_imports(page):
    """Exercise the file picker and rejection flow without persisting fixtures."""
    def load(report):
        raw = report if isinstance(report, bytes) else json.dumps(report).encode()
        page.set_input_files('#file', {'name':'result.json', 'mimeType':'application/json', 'buffer':raw})

    def rejected(report):
        load(report)
        page.wait_for_selector('#error:visible, #report:visible')
        assert page.is_visible('#error') and not page.is_visible('#report'), report
        page.click('#dismiss')

    empty = dict(schema_version=1, summary=dict(train_rows=0, eval_rows=0, valid_rows=0,
                 errors=0, warnings=0, truncated=False), counts={}, issues=[])
    load(empty)
    page.wait_for_selector('#empty')
    assert '没有可检查的记录' in page.inner_text('#empty')
    page.click('#close')
    # A claimed pass cannot contain hidden findings or an invalid UTF-8 byte.
    rejected(dict(empty, counts={'INVALID_JSON':1}))
    rejected(dict(empty, counts=None))
    rejected(dict(empty, counts={'UNKNOWN_RULE':0}))
    rejected(json.dumps(dict(empty, note='bad-byte')).encode().replace(b'bad-byte', b'\xff'))
    for limit in [0, 2]:
        short = deepcopy(expected)
        short['summary']['truncated'] = True
        short['issues'] = short['issues'][:limit]
        rejected(dict(short, counts={'INVALID_JSON':4, 'DUPLICATE_PAIR':5}))
        if limit:
            rejected(dict(short, counts={'INVALID_JSON':4, 'DUPLICATE_PAIR':4}))
    invalid = deepcopy(expected)
    invalid['issues'][0]['at'] = 'prompt'
    rejected(invalid)
    def one_error(code, path=None):
        issue = dict(code=code, severity='error', split='train', line=1, related=None)
        if path is not None:
            issue['at'] = path
        return dict(schema_version=1, summary=dict(train_rows=1, eval_rows=0, valid_rows=0,
                    errors=1, warnings=0, truncated=False), counts={code:1}, issues=[issue])

    paths = {
        'INVALID_MESSAGE': ['chosen[1]', 'prompt[0].content', 'rejected[0].role'],
        'INVALID_TURN': ['prompt', 'chosen', 'rejected[1].role'],
        'CONTEXT_MISMATCH': ['rejected[0]', 'rejected[10]'],
    }
    for code, accepted in paths.items():
        for path in accepted:
            load(one_error(code, path))
            page.wait_for_selector('#at')
            assert page.text_content('#at') == path
            page.click('#close')

    bad_paths = {
        'INVALID_TURN': ['prompt[0].content', 'chosen[1]', 'chosen[0].tool_calls',
                         'raw-message', 'prompt[-1].role', 'rejected[1].role\n'],
        'INVALID_MESSAGE': ['prompt', 'prompt.role', 'chosen[0].secret', 'chosen[0].content USER_TEXT',
                            'chosen[03].content', 'rejected[2147483648].content'],
        'CONTEXT_MISMATCH': ['prompt[0]', 'chosen[0]', 'rejected', 'rejected[1].role'],
    }
    for code, invalid_paths in bad_paths.items():
        rejected(one_error(code))
        for path in invalid_paths:
            rejected(one_error(code, path))
            assert 'USER_TEXT' not in page.inner_text('body')

    # Truncation hides a suffix. It cannot move a finding before a visible
    # eval issue, reuse a referenced row or turn an invalid train row into evidence.
    for code in ['CROSS_SPLIT_PAIR', 'SHARED_PROMPT']:
        prefix = one_error('INVALID_RECORD')
        prefix['summary'].update(eval_rows=2, valid_rows=2, warnings=1, truncated=True)
        prefix['counts'][code] = 1
        rejected(prefix)  # the only train record is invalid
        prefix['summary'].update(train_rows=2, eval_rows=1)
        load(prefix)      # the other train record can supply evidence
        page.wait_for_selector('#limited')
        page.click('#close')
        prefix['issues'][0]['split'] = 'eval'
        rejected(prefix)  # no eval row remains

    late = one_error('INVALID_RECORD')
    late['summary'].update(train_rows=3, eval_rows=1, valid_rows=2, errors=2, truncated=True)
    late['counts']['INVALID_RECORD'] = 2
    late['issues'][0]['split'] = 'eval'
    rejected(late)  # a hidden error cannot be in train after eval started

    reserved = dict(schema_version=1,
                    summary=dict(train_rows=4, eval_rows=0, errors=1, warnings=2, valid_rows=3, truncated=True),
                    counts={'DUPLICATE_PAIR':2, 'INVALID_JSON':1},
                    issues=[dict(code='DUPLICATE_PAIR',severity='warning',split='train',line=n,
                                 related=dict(split='train',line=n-2)) for n in (3,4)])
    rejected(reserved)  # two distinct reference rows and two warning rows already fill train
    reserved['issues'][1]['related']['line'] = 1
    load(reserved)      # two duplicates can share their original row
    page.wait_for_selector('#limited')
    page.click('#close')

    tools = deepcopy(chat)
    for field in ['tool_calls', 'function_call']:
        path = 'chosen[0].' + field
        tools['issues'][1]['at'] = path
        load(tools)
        page.wait_for_selector('#report')
        page.select_option('#rule', 'INVALID_MESSAGE')
        assert page.text_content('#at') == path
        page.click('#close')
    # A prefix may end in either split. Loading every length also exercises
    # referenced rows shared by several diagnostics and summary-only reports.
    for example in (expected, chat):
        for limit in range(len(example['issues'])):
            short = deepcopy(example)
            short['issues'] = short['issues'][:limit]
            short['summary']['truncated'] = True
            load(short)
            page.wait_for_selector('#limited:visible, #error:visible')
            assert page.is_visible('#limited') and page.is_visible('#totals'), (limit, short)
            assert page.text_content('#errors') == str(example['summary']['errors'])
            assert page.text_content('#warnings') == str(example['summary']['warnings'])
            page.click('#close')
    # Empty physical lines make the largest line number exceed the row count.
    sparse = deepcopy(expected)
    sparse['issues'][-1]['line'] = 100
    load(sparse)
    page.wait_for_selector('#report')
    page.click('#close')
    for index, patch in [
        (0, {'related':{'split':'train','line':3}}),  # self reference
        (0, {'related':{'split':'train','line':4}}),  # future reference
        (1, {'line':3}),                                # repeated location
        (6, {'related':{'split':'train','line':5}}),  # error row cannot be a source
        (7, {'related':{'split':'eval','line':1}}),   # wrong split
    ]:
        invalid = deepcopy(expected)
        invalid['issues'][index].update(patch)
        rejected(invalid)
    rejected(dict(expected, summary=dict(expected['summary'], train_rows=7, eval_rows=4)))

with sync_playwright() as api:
    with api.chromium.launch(executable_path=args.browser, headless=True) as browser:
        for width, height in [(1280,850), (390,844)]:
            page = browser.new_page(viewport=dict(width=width, height=height), offline=True)
            page.set_default_timeout(5500)
            errors, remote = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: remote.append(r.url) if r.url.startswith(('http:', 'https:')) else None)
            page.goto(args.html.resolve().as_uri())
            def snapshot(tag):
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if args.screens:
                    args.screens.mkdir(exist_ok=True, parents=True)
                    page.screenshot(path=args.screens/f'{tag}{width}.png', full_page=True)
            assert page.locator('#checker').is_visible(), errors
            snapshot('home')
            page.set_input_files('#trainFile', examples/'train.jsonl')
            page.set_input_files('#evalFile', examples/'eval.jsonl')
            page.click('#run')
            page.wait_for_selector('#report')
            assert page.text_content('#errors')=='4' and page.text_content('#warnings')=='4'
            snapshot('detail')
            with page.expect_download() as info:
                page.click('#download')
            report = json.loads(info.value.path().read_text('utf-8'))
            assert report == expected, report
            page.fill('#search','CROSS_SPLIT_PAIR')
            page.locator('#code').filter(has_text='CROSS_SPLIT_PAIR').wait_for()
            page.click('#reset')
            page.click('#close')
            page.set_input_files('#file', examples/'report.json')
            page.wait_for_selector('#report')
            assert page.locator('#download').is_hidden()
            page.click('#close')
            test_imports(page)
            test_chat(page, snapshot)
            page.click('#demo')
            page.wait_for_selector('#report')
            assert page.text_content('#valid') == '7'
            assert page.is_visible('#download')
            page.click('#close')
            page.set_input_files('#trainFile', examples/'clean.jsonl')
            if page.is_visible('#evalClear'):
                page.click('#evalClear')
            page.click('#run')
            page.wait_for_selector('#empty')
            assert page.text_content('#valid')=='3' and page.text_content('#errors')=='0'
            assert not errors and not remote, (errors,remote)
            print('offline UI passed at width',width)
            page.close()
