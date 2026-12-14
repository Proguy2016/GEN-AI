"""Page object for 'Practice Portal | Sign in'.

Generated from inspection insp_5c4ffc464954. Every locator below was
observed on that page and matched exactly one element.
"""

from playwright.sync_api import Page

from pages.base_page import BasePage


class PracticePortalSignInPage(BasePage):
    URL = 'http://127.0.0.1:8001/v1/index.html'

    def __init__(self, page: Page):
        super().__init__(page)
        # el_001: <input> 'Username'
        self.username_input = page.get_by_role("textbox", name="Username", exact=True)
        # el_002: <input> 'Password'
        self.password_input = page.get_by_role("textbox", name="Password", exact=True)
        # el_004: <button> 'Log in'
        self.log_in_button = page.get_by_role("button", name="Log in", exact=True)
        # el_005: <button> 'Reset'
        self.reset_button = page.get_by_role("button", name="Reset", exact=True)

    def fill_username_input(self, value: str):
        self.username_input.fill(value)

    def fill_password_input(self, value: str):
        self.password_input.fill(value)

    def click_log_in_button(self):
        self.log_in_button.click()

    def click_reset_button(self):
        self.reset_button.click()
