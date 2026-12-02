"""Exercise short and full questionnaires through the public buttons."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'skills/zhiqu/scripts'))
from planning_intake import intake


@unittest.skipUnless(importlib.util.find_spec('playwright'), '需要 Playwright 才能实测问卷')
class PlanningIntakeBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.driver = sync_playwright().start()
        cls.addClassCleanup(cls.driver.stop)
        try:
            cls.browser = cls.driver.chromium.launch(channel='chrome')
        except Exception:
            cls.browser = cls.driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def open_form(self, kind):
        page = self.browser.new_page(viewport={'width': 375, 'height': 812})
        self.addCleanup(page.close)
        page.set_default_timeout(8000)
        page.route('https://**/*', lambda route: route.abort())
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value: {writeText: async text => {window.copiedProfile = text;}}
        })""")
        page.goto((ROOT / 'index.html').as_uri())
        page.locator(f'a[href="{kind}.html"]').click()
        return page

    def copy(self, page):
        page.evaluate('window.copiedProfile = null')
        page.get_by_role('button', name='复制我的画像').click()
        page.wait_for_function('window.copiedProfile !== null')
        raw = page.evaluate('window.copiedProfile')
        return intake(raw), json.loads(raw)

    def test_short_answers_reach_consultation_without_inferred_preferences(self):
        for kind in ('grad', 'career'):
            with self.subTest(kind=kind):
                page = self.open_form(kind)
                self.assertEqual(page.locator('.q:visible').first.get_attribute('data-profile-id'), 'worry')
                result, profile = self.copy(page)
                self.assertIsNone(result['concern'])
                self.assertEqual(profile['counts']['answered'], 0)
                self.assertEqual(result['answers'], [])
                worry = '家里只能再支持我一年，我想先看看有哪些选择。'
                page.locator('#worry').fill(worry)
                result, profile = self.copy(page)
                self.assertEqual(profile['intake_mode'], 'brief')
                self.assertEqual(profile['counts']['answered'], 1)
                self.assertEqual(result['concern']['a'], worry)
                self.assertEqual(profile['rank'], [])
                self.assertEqual(profile['derived'], {})
                page.reload()
                self.assertEqual(page.locator('#worry').input_value(), worry)
                self.assertEqual(page.get_by_role('button', name='先答几题').get_attribute('aria-pressed'), 'true')

    def test_delayed_full_copy_cannot_replace_newer_short_copy(self):
        page = self.open_form('grad')
        page.get_by_role('button', name='完整问卷').click()
        page.locator('#name').fill('仅完整画像可见')
        page.evaluate("""() => {
          const seal = zhiquSeal;
          zhiquSeal = async profile => {
            if (profile.intake_mode === 'full') await new Promise(resolve => {window.resumeFull = resolve;});
            return seal(profile);
          };
          window.pendingFull = zhiquCopy(zhiquProfile('grad'), true);
        }""")
        page.get_by_role('button', name='先答几题').click()
        page.locator('#worry').fill('只复制这句话')
        result, _ = self.copy(page)
        page.evaluate('async () => {window.resumeFull(); await window.pendingFull;}')
        self.assertNotIn('仅完整画像可见', page.evaluate('window.copiedProfile'))
        self.assertNotIn('仅完整画像可见', page.locator('#summary').input_value())
        self.assertEqual(result['concern']['a'], '只复制这句话')

    def test_switching_modes_preserves_details_but_a_changed_condition_clears_them(self):
        for kind, trigger, initial, changed, detail in (
            ('grad', 'stage', '已有录取在比较', '还在考虑要不要读研', 'offers'),
            ('career', 'job_stage', '已经在面试', '还没开始', 'applied_roles'),
        ):
            with self.subTest(kind=kind):
                page = self.open_form(kind)
                page.get_by_role('button', name='完整问卷').click()
                page.locator(f'input[name="{trigger}"][value="{initial}"] + span').click()
                page.locator(f'#{detail}').fill('完整问卷的条件追问')
                page.locator('.rank-item').first.click()
                page.locator('#birthdate').fill('2001-01-11')
                page.get_by_role('button', name='先答几题').click()
                page.locator('#worry').fill('想先弄清该考虑哪条路')
                _, short = self.copy(page)
                self.assertIn(detail, short['collapsed'])
                self.assertNotIn('完整问卷的条件追问', json.dumps(short, ensure_ascii=False))
                self.assertEqual(short['rank'], [])
                self.assertEqual(short['derived'], {})
                page.reload()
                page.get_by_role('button', name='完整问卷').click()
                self.assertEqual(page.locator(f'#{detail}').input_value(), '完整问卷的条件追问')
                self.assertEqual(page.locator('.rank-item.on').count(), 1)
                self.assertEqual(page.locator('#birthdate').input_value(), '2001-01-11')
                page.get_by_role('button', name='先答几题').click()
                page.locator(f'input[name="{trigger}"][value="{changed}"] + span').click()
                page.get_by_role('button', name='完整问卷').click()
                page.locator(f'input[name="{trigger}"][value="{initial}"] + span').click()
                self.assertEqual(page.locator(f'#{detail}').input_value(), '')

    def test_choosing_other_in_short_form_opens_its_text_box(self):
        # 先答几题里选了“其他”，必须能接着写明是什么；否则点了像没反应，画像里也只剩“其他”。
        page = self.open_form('career')
        self.assertEqual(page.get_by_role('button', name='先答几题').get_attribute('aria-pressed'), 'true')
        self.assertFalse(page.locator('#degree_other').is_visible())
        page.locator('input[name="degree"][value="其他"] + span').click()
        self.assertTrue(page.locator('#degree_other').is_visible())
        page.locator('#degree_other').fill('高职本科在读')
        _, profile = self.copy(page)
        self.assertIn('高职本科在读', json.dumps(profile, ensure_ascii=False))
        self.assertNotIn('degree_other', profile['collapsed'])

    def test_mode_buttons_stay_put_and_intro_card_shows_in_both_modes(self):
        # 说明卡在两种模式下都显示，按钮上方内容不变，所以来回切换时按钮不上下跳。
        for kind in ('grad', 'career'):
            for width, height in ((1280, 900), (375, 812)):
                with self.subTest(kind=kind, width=width):
                    page = self.open_form(kind)
                    page.set_viewport_size({'width': width, 'height': height})
                    page.evaluate('window.scrollTo(0, 0)')
                    tops = []
                    for name in ('完整问卷', '先答几题', '完整问卷'):
                        button = page.get_by_role('button', name=name)
                        tops.append(button.evaluate('b => b.getBoundingClientRect().top + scrollY'))
                        button.click()
                        self.assertTrue(page.locator('.intro').is_visible())
                        self.assertTrue(page.locator('.intro .how').is_visible())
                    tops.append(page.get_by_role('button', name='完整问卷').evaluate('b => b.getBoundingClientRect().top + scrollY'))
                    self.assertEqual(len(set(tops)), 1, tops)

    def test_placeholders_fit_and_every_box_in_a_multi_box_question_is_named(self):
        # 手机和电脑宽度下，单行框的提示文字不能被截断；一题多个框时，每个框都要有能看见、能被读屏读到的名字。
        for kind in ('gaokao', 'grad', 'career'):
            for width, height in ((1280, 900), (375, 812)):
                with self.subTest(kind=kind, width=width):
                    page = self.browser.new_page(viewport={'width': width, 'height': height})
                    self.addCleanup(page.close)
                    page.route('https://**/*', lambda route: route.abort())
                    page.goto((ROOT / f'{kind}.html').as_uri() + '?view=full')
                    page.add_style_tag(content='[hidden]{display:block!important}.followup{display:block!important}')
                    problems = page.evaluate("""() => {
                      const out = [], ctx = document.createElement('canvas').getContext('2d');
                      for (const el of document.querySelectorAll('input[placeholder]:not([placeholder=""])')) {
                        const cs = getComputedStyle(el); ctx.font = cs.font;
                        const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
                        if (el.clientWidth && ctx.measureText(el.placeholder).width > room) out.push('cut: ' + el.id + ' ' + el.placeholder);
                      }
                      for (const q of document.querySelectorAll('.q')) {
                        const boxes = [...q.querySelectorAll('input:not([type=radio]):not([type=checkbox]),textarea')].filter(i => i.closest('.q') === q);
                        if (boxes.length < 2) continue;
                        for (const el of boxes) {
                          const named = (el.id && document.querySelector('label[for="' + el.id + '"]')) || el.getAttribute('aria-label') ||
                            (el.getAttribute('aria-labelledby') || '').split(' ').some(id => { const t = document.getElementById(id); return t && t.textContent.trim(); });
                          if (!named) out.push('unnamed: ' + el.id);
                        }
                      }
                      return out;
                    }""")
                    self.assertEqual(problems, [])

    def test_tag_line_stays_on_one_line(self):
        for kind in ('gaokao', 'grad', 'career'):
            for width, height in ((1280, 900), (375, 812)):
                with self.subTest(kind=kind, width=width):
                    page = self.browser.new_page(viewport={'width': width, 'height': height})
                    self.addCleanup(page.close)
                    page.route('https://**/*', lambda route: route.abort())
                    page.goto((ROOT / f'{kind}.html').as_uri())
                    lines = page.evaluate("""() => { const t = document.querySelector('.hero .tag');
                      return Math.round(t.getBoundingClientRect().height / parseFloat(getComputedStyle(t).lineHeight)); }""")
                    self.assertEqual(lines, 1)
