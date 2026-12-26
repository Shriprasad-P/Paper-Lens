import os
import unittest
from unittest import mock

from backend.app.core.config import Settings


class WidgetSettingTests(unittest.TestCase):
    def test_widgets_default_off(self) -> None:
        self.assertFalse(Settings().walkthrough_widgets_enabled)

    def test_env_turns_widgets_on(self) -> None:
        with mock.patch.dict(os.environ, {"PAPERLENS_WALKTHROUGH_WIDGETS": "true"}):
            self.assertTrue(Settings.from_env().walkthrough_widgets_enabled)

    def test_env_unset_keeps_widgets_off(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PAPERLENS_WALKTHROUGH_WIDGETS", None)
            self.assertFalse(Settings.from_env().walkthrough_widgets_enabled)


if __name__ == "__main__":
    unittest.main()
