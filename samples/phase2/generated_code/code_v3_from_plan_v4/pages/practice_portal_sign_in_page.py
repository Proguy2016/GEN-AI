"""Page object for 'Practice Portal | Sign in'.

Generated from inspection insp_597b9e838fb0. Every locator below was
observed on that page and matched exactly one element.
"""

from playwright.sync_api import Page

from pages.base_page import BasePage


class PracticePortalSignInPage(BasePage):
    URL = 'http://127.0.0.1:8001/v2/index.html'

    def __init__(self, page: Page):
        super().__init__(page)
        # el_002: <input> 'Username'
        self.username_input = page.get_by_role("textbox", name="Username", exact=True)
        # el_003: <input> 'Password'
        self.password_input = page.get_by_role("textbox", name="Password", exact=True)
        # el_005: <button> 'Sign in'
        self.log_in_button = page.get_by_role("button", name="Sign in", exact=True)
        # el_006: <button> 'Reset'
        self.reset_button = page.locator("#reset-bottom")

    def fill_username_input(self, value: str):
        self.username_input.fill(value)

    def fill_password_input(self, value: str):
        self.password_input.fill(value)

    def click_log_in_button(self):
        self.log_in_button.click()

    def click_reset_button(self):
        self.reset_button.click()
