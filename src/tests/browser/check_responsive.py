"""Optional browser regression: use the real static assets with a synthetic LAN API.
Requires Playwright and an existing Chromium installation; no product dependencies.
"""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

SIZES = [(320,568),(360,800),(390,844),(430,932),(768,1024),(844,390),
         (900,550),(1024,768),(1366,768),(1920,1080)]
MODEL = 'namespace/' + 'long-model-name-without-breaks-' * 8 + ':latest'

def check(browser, root, css, width, height):
    context = browser.new_context(viewport={'width':width,'height':height},
                                  has_touch=width <= 844, is_mobile=width <= 844)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    state = dict(game=1, round=1, turn=0, turns_per_round=8, total_rounds=2,
                 round_active=False, phase='waiting_prompts', model=MODEL, player_id=1,
                 players=[dict(id=1,ready=False),dict(id=2,ready=False)],
                 bots=[dict(id=1,x=.2,y=.3,rot=0,health=30,shield=True,last_cmd='M'),
                       dict(id=2,x=.8,y=.7,rot=180,health=30,shield=False,last_cmd='S0')])
    # Offline document rendering: use the real HTML/JS and CSS, with a synthetic API.
    # No browser navigation or connection to the actual LAN server is needed.
    page.evaluate("""state => {
      window.__submitted = [];
      window.fetch = async (path, options = {}) => {
        if (path.startsWith('/api/v1/state/')) return {ok:true,json:async()=>state};
        if (path.startsWith('/api/v1/prompts/') && options.method === 'POST') {
          window.__submitted.push(JSON.parse(options.body));
          state.players[0].ready = true;
          return {ok:true,json:async()=>({accepted:true,waiting_for_opponent:true})};
        }
        throw Error('Unexpected request: '+path);
      };
    }""", state)
    html = (root/'index.html').read_text(encoding='utf-8')
    html = html.replace('<link rel="stylesheet" href="/assets/styles.css">',
                        '<style>'+css.read_text(encoding='utf-8')+'</style>')
    for filename in ('translations.js','app.js'):
        html = html.replace(f'<script src="/assets/{filename}" defer></script>',
                            '<script>'+(root/filename).read_text(encoding='utf-8')+'</script>')
    page.set_content(html)
    expect(page.locator('#submit')).to_be_enabled(timeout=5000)
    for lang in ['en','es']:
        page.locator(f'[data-language="{lang}"]').click()
        expect(page.locator('html')).to_have_attribute('lang',lang)
        metrics = page.evaluate('''() => {
          const r = s => document.querySelector(s).getBoundingClientRect().toJSON();
          return {width:document.documentElement.clientWidth, scroll:document.documentElement.scrollWidth,
            arena:r('#arena'), panel:r('.arena-panel'), controls:r('.controls'),
            input:r('#prompt'), submit:r('#submit'), model:r('#model'),
            buttons:[...document.querySelectorAll('header button')].map(b=>b.getBoundingClientRect().height)};
        }''')
        assert abs(metrics['width']-width)<=1, ('viewport width',metrics['width'],width)
        assert metrics['scroll'] <= metrics['width']+1, ('horizontal overflow', metrics['scroll'],metrics['width'])
        a=metrics['arena']; p=metrics['panel']; c=metrics['controls']; m=metrics['model']
        assert abs(a['width']-a['height']) <= 1 and a['width']>200, ('arena geometry',a)
        assert a['left']>=p['left'] and a['right']<=p['right']+1
        assert m['right']<=metrics['width']+1
        if width>=900 and height>=550:
            assert c['left']>=p['right']-1, ('desktop columns',p,c)
        else:
            assert c['top']>=p['bottom']-1, ('stacked panels',p,c)
        assert min(metrics['buttons']+[metrics['submit']['height']])>=44, 'touch targets'
        page.locator('#help-button').click()
        expect(page.locator('#help-dialog')).to_be_visible()
        d=page.locator('#help-dialog').bounding_box()
        assert d['x']>=0 and d['y']>=0 and d['x']+d['width']<=width+1 and d['y']+d['height']<=height+1, ('dialog outside viewport',d)
        page.locator('#help-dialog button').click()
        expect(page.locator('#help-dialog')).not_to_be_visible()
    page.locator('#prompt').fill('Move forward.')
    if (width, height) == (390, 844):
        for w, h in [(844, 390), (390, 844)]:
            page.set_viewport_size({'width': w, 'height': h})
            expect(page.locator('#prompt')).to_have_value('Move forward.')
            assert page.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1')
    page.locator('#submit').scroll_into_view_if_needed()
    page.locator('#submit').click()
    expect(page.locator('#prompt')).to_have_value('')
    expect(page.locator('#submit')).to_be_disabled()
    submitted = page.evaluate('window.__submitted')
    assert submitted == [{'prompt':'Move forward.'}], submitted
    assert not errors, errors
    context.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web-root',required=True,type=Path)
    parser.add_argument('--css',type=Path,help='Optional CSS override for baseline comparison')
    parser.add_argument('--chromium',help='Path to an existing Chromium executable; otherwise use Playwright browser')
    args=parser.parse_args()
    css=args.css or args.web_root/'styles.css'
    failed=0
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=args.chromium, headless=True)
        for w,h in SIZES:
            try:
                check(browser,args.web_root,css,w,h)
                print(f'PASS {w}x{h}',flush=True)
            except Exception as exc:
                failed+=1
                print(f'FAIL {w}x{h}: {exc}',flush=True)
        browser.close()
    print(f'{len(SIZES)-failed}/{len(SIZES)} viewports passed (EN/ES, simulated API)')
    return int(bool(failed))

if __name__=='__main__':
    raise SystemExit(main())
