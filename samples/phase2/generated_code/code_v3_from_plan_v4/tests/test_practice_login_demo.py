"""Tests for suite 'Practice login (demo)', generated from approved plan v4.

Each test function follows one approved test case. Locators live in the page object.
"""

from playwright.sync_api import Page, expect

from pages.practice_portal_sign_in_page import PracticePortalSignInPage


def test_tc1_valid_login_checked_by_tester(page: Page):
    'TC1: Valid Login (checked by tester) (requirements: R1)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.fill_username_input('tester')
    practice_portal_sign_in_page.fill_password_input('secret123')
    practice_portal_sign_in_page.click_log_in_button()

    # expected (requirement)
    expect(practice_portal_sign_in_page.body()).to_contain_text('Welcome, User!')
    # expected (tester)
    expect(practice_portal_sign_in_page.username_input).to_have_value('tester')


def test_tc2_invalid_credentials(page: Page):
    'TC2: Invalid Credentials (requirements: R2)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.fill_username_input('wronguser')
    practice_portal_sign_in_page.fill_password_input('wrongpass')
    practice_portal_sign_in_page.click_log_in_button()

    # expected (requirement)
    expect(practice_portal_sign_in_page.body()).to_contain_text('Invalid credentials')


def test_tc3_empty_fields_validation(page: Page):
    'TC3: Empty Fields Validation (requirements: R3)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.click_log_in_button()

    # expected (requirement)
    assert 'Please fill in both fields' in practice_portal_sign_in_page.wait_for_dialog_text(), 'Expected a dialog containing Please fill in both fields'


def test_tc4_reset_form(page: Page):
    'TC4: Reset Form (requirements: R4)'
    practice_portal_sign_in_page = PracticePortalSignInPage(page)
    practice_portal_sign_in_page.open()

    practice_portal_sign_in_page.fill_username_input('someuser')
    practice_portal_sign_in_page.fill_password_input('somepass')
    practice_portal_sign_in_page.click_reset_button()

    # expected (requirement)
    expect(practice_portal_sign_in_page.username_input).to_have_value('')
    # expected (requirement)
    expect(practice_portal_sign_in_page.password_input).to_have_value('')
