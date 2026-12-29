"""思い出アルバム拡張（omoide）：利用規約（/tos）と投稿ルール（/rules）。"""

import re

from django.test import TestCase, override_settings

from files.tests import create_account


class TermsTest(TestCase):
    def test_both_pages_open_without_signing_in_and_link_to_each_other(self):
        self.assertContains(self.client.get("/tos"), 'href="/rules"')
        self.assertContains(self.client.get("/rules"), 'href="/tos"')

    @override_settings(OMOIDE_OPERATOR_NAME="思い出の会")
    def test_the_operator_name_is_shown_when_set(self):
        self.assertContains(self.client.get("/tos"), "思い出の会")

    def test_the_signup_page_links_to_both(self):
        response = self.client.get("/accounts/signup/")
        self.assertContains(response, 'href="/tos" target="_blank"')
        self.assertContains(response, 'href="/rules" target="_blank"')

    def test_the_rules_mention_review_only_when_it_is_on(self):
        with override_settings(MEDIA_IS_REVIEWED=False):
            self.assertContains(self.client.get("/rules"), "確認してから公開")
        with override_settings(MEDIA_IS_REVIEWED=True):
            self.assertNotContains(self.client.get("/rules"), "確認してから公開")

    def menu(self):
        """サイドメニューに足した項目のリンク先。画面が読むのは mainMenuExtraItems だけ（navMenuItems は使われない）"""
        html = self.client.get("/").content.decode()
        items = re.search(r"mainMenuExtraItems: \[(.*?)\],", html, re.S)
        return re.findall(r'link: "([^"]+)"', items.group(1)) if items else []

    def test_the_side_menu_links_to_our_pages(self):
        self.assertEqual(self.menu(), ["/map", "/timeline", "/rules"])

    def test_the_review_menu_is_for_editors_only(self):
        self.client.force_login(create_account(username="hanako"))
        self.assertNotIn("/review", self.menu())
        self.client.force_login(create_account(username="unei", is_editor=True))
        self.assertIn("/review", self.menu())
