"""Base page object shared by every generated page class (Page Object Model)."""

from playwright.sync_api import Page


class BasePage:
    URL = ""

    def __init__(self, page: Page):
        self.page = page
        self.dialog_messages = []
        # Browser alerts/confirms are recorded and accepted, so tests can check their text.
        page.on("dialog", self.handle_dialog)

    def handle_dialog(self, dialog):
        self.dialog_messages.append(dialog.message)
        dialog.accept()

    def open(self):
        self.page.goto(self.URL)

    def body(self):
        return self.page.locator("body")

    def wait_for_dialog_text(self, timeout_ms: int = 5000) -> str:
        """Wait until a dialog has appeared (or the timeout passes) and return its text."""
        waited = 0
        while not self.dialog_messages and waited < timeout_ms:
            self.page.wait_for_timeout(100)
            waited += 100
        return " | ".join(self.dialog_messages)
