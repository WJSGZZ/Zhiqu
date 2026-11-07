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
            ('career', 'degree', '其他', '本科', 'degree_other'),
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
