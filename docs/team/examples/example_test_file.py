"""Tests for suite 'Practice login', generated from approved plan v2.

Each test function follows one approved test case. Locators live in the page object.
"""

from playwright.sync_api import Page, expect

from pages.practice_portal_sign_in_page import PracticePortalSignInPage


def test_tc1_valid_login_shows_welcome(page: Page):
    'TC1: Valid login shows welcome (requirements: R1)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.fill_username_input('tester')
    practice_portal_sign_in_page.fill_password_input('secret123')
    practice_portal_sign_in_page.click_log_in_button()

    # expected (requirement)
    expect(practice_portal_sign_in_page.body()).to_contain_text('Welcome, User!')


def test_tc2_reset_clears_username(page: Page):
    'TC2: Reset clears username (requirements: R2)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.fill_username_input('abc')
    practice_portal_sign_in_page.click_reset_button()

    # expected (requirement)
    expect(practice_portal_sign_in_page.username_input).to_have_value('')
