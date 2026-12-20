"""Exercise multi-monitor capture and input without sending game actions."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import screen_capture
import utils
from event_script.farm_automation import FarmAutomation, FarmAutomationSettings
from screen_capture import GameScreenCapture, ScreenCaptureUnavailable


class DesktopTestCase(unittest.TestCase):
    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()


class GameCaptureTests(DesktopTestCase):
    def setUp(self):
        self.window = SimpleNamespace(left=4152, top=588, width=80, height=60)
        self.capture = GameScreenCapture(lambda: self.window)
        self.frame = Image.new("RGB", (80, 60))
        self.button = Image.new("RGB", (12, 10), "white")
        self.button.paste("blue", (2, 2, 10, 8))
        self.frame.paste(self.button, (21, 16))
        self.desktop = self.start_patch(patch.object(
            screen_capture.gui, "screenshot", return_value=self.frame,
        ))
        self.grab = self.start_patch(patch("PIL.ImageGrab.grab", return_value=self.frame))
        self.fallback = self.start_patch(patch.object(
            screen_capture, "grab_window", return_value=(Image.new("RGB", (80, 60)), (0, 0)),
        ))

    def test_matches_follow_window_across_displays(self):
        for x, y in [(4152, 588), (-1500, -300), (150, 120)]:
            with self.subTest(origin=(x, y)):
                self.window.left, self.window.top = x, y
                box = (x + 21, y + 16, 12, 10)
                self.assertEqual(self.capture.locate(self.button), box)
                self.grab.assert_called_with(bbox=(x, y, x + 80, y + 60), all_screens=True)
                region = (x + 10, y + 10, 40, 30)
                self.assertEqual(self.capture.locate(self.button, region=region), box)
                self.assertEqual(self.capture.screenshot(region=box), self.button)
        self.desktop.assert_not_called()
        self.fallback.assert_not_called()

    def test_without_game_keeps_desktop_capture(self):
        self.window = None
        self.assertEqual(self.capture.screenshot(), self.frame)
        self.desktop.assert_called_once_with()
        self.grab.assert_not_called()

    def test_black_desktop_uses_client_origin(self):
        self.grab.return_value = Image.new("RGB", (80, 60))
        self.fallback.return_value = self.frame, (4160, 619)
        self.assertEqual(self.capture.locate(self.button), (4181, 635, 12, 10))

    def test_both_frames_black_retry(self):
        self.grab.return_value = Image.new("RGB", (80, 60))
        with self.assertRaises(ScreenCaptureUnavailable):
            self.capture.screenshot()


class DesktopClickTests(DesktopTestCase):
    def setUp(self):
        self.move = self.start_patch(patch.object(utils.gui, "moveTo"))
        self.click = self.start_patch(patch.object(utils.key, "click"))
        self.position = self.start_patch(patch.object(utils.key, "position"))

    def test_button_center_on_right_monitor(self):
        self.position.return_value = (4300, 800)
        utils.pressButton((4290, 790, 20, 20))
        self.move.assert_called_once_with(4300, 800, _pause=False)
        self.click.assert_called_once_with()

    def test_farm_shift_click_on_left_monitor(self):
        self.position.return_value = (-900, 300)
        farm = FarmAutomation(FarmAutomationSettings(shift_click_delay_seconds=0))
        with patch.object(utils.key, "keyDown"), patch.object(utils.key, "keyUp"):
            farm.hold_shift_and_click_positions([(-900, 300)])
        self.move.assert_called_once_with(-900, 300, _pause=False)
        self.click.assert_called_once_with()

    def test_cursor_clipped_to_wrong_display_does_not_click(self):
        self.position.return_value = (3839, 800)
        with self.assertRaises(ScreenCaptureUnavailable):
            utils.pressButton((4290, 790, 20, 20))
        self.click.assert_not_called()
