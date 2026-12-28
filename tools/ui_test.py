"""Optional integration test for the locally built HTML. Requires Playwright + Chromium."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--browser', help='Local Chromium/Chrome executable path')
p.add_argument('--html', type=Path, default=root/'_build'/'PairLint.html')
p.add_argument('--screens', type=Path)
args = p.parse_args()
examples = root / 'examples'
expected = json.loads((examples/'report.json').read_text('utf-8'))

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
