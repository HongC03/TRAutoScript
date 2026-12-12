"""Exercise the reminder without opening a window or sending game input."""

import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from event_script import farm_reminder as reminder


class FarmPopupTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.now = 0
        self.actions = {}
        self.buttons = {}
        self.tk = Mock()
        self.window = self.tk.Tk.return_value
        self.window.update.side_effect = self.process_events
        self.tk.Button.side_effect = self.register_button
        self.start_patch(patch.dict("sys.modules", tkinter=self.tk))
        self.start_patch(patch.object(reminder, "log"))
        clock = self.start_patch(patch.object(reminder, "time"))
        clock.monotonic.side_effect = lambda: self.now
        clock.time.return_value = 100
        self.stop.wait = Mock(side_effect=self.tick)
        self.due = self.start_patch(patch.object(reminder, "read_next_farm_at", return_value=90))
        self.game = self.start_patch(patch.object(reminder, "get_tales_runner_window"))
        self.focus = self.start_patch(patch.object(reminder, "focus_tales_runner", return_value=True))

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def register_button(self, parent, *, text, command, **style):
        self.buttons[text] = command
        return Mock()

    def tick(self, seconds):
        self.now = round(self.now + seconds, 2)
        self.assertLess(self.now, 10, "Popup did not finish")

    def process_events(self):
        if self.now in self.actions:
            self.actions.pop(self.now)()

    def popup(self, auto=True):
        return reminder.confirm_farm_run(Path("unused.json"), self.stop, auto_confirm=auto)

    def test_unanswered_countdown(self):
        self.assertIs(self.popup(), True)
        self.assertEqual(self.now, 5)
        self.focus.assert_called_once()
        label = self.tk.Label
        prompts = [label.call_args.kwargs["text"]]
        prompts.extend(call.kwargs["text"] for call in label.return_value.configure.call_args_list)
        self.assertEqual(len(prompts), 5)
        for seconds, text in zip(range(5, 0, -1), prompts):
            self.assertIn(f"{seconds}s", text)

    def test_manual_mode_still_waits(self):
        self.actions[7] = lambda: self.buttons["No"]()
        self.assertIs(self.popup(auto=False), False)
        self.game.assert_not_called()

    def test_ok_starts_early(self):
        self.actions[2] = lambda: self.buttons["OK"]()
        self.assertIs(self.popup(), True)
        self.assertEqual(self.now, 2)

    def test_no_at_deadline_wins(self):
        self.actions[5] = lambda: self.buttons["No"]()
        self.assertIs(self.popup(), False)
        self.game.assert_not_called()

    def test_close_cancels(self):
        self.actions[2] = lambda: self.window.protocol.call_args.args[1]()
        self.assertIs(self.popup(), False)
        self.game.assert_not_called()

    def test_escape_cancels(self):
        self.actions[2] = lambda: self.window.bind.call_args.args[1](None)
        self.assertIs(self.popup(), False)
        self.game.assert_not_called()

    def test_stop_at_deadline_wins(self):
        self.actions[5] = self.stop.set
        self.assertIs(self.popup(), False)
        self.game.assert_not_called()

    def test_rescheduled_while_popup_open(self):
        self.due.return_value = 200
        self.assertIsNone(self.popup())
        self.game.assert_not_called()

    def test_missing_game_disarms_timer_until_manual_retry(self):
        self.game.side_effect = [None, Mock()]
        self.actions[7] = lambda: self.buttons["OK"]()
        self.assertIs(self.popup(), True)
        self.assertEqual(self.now, 7)
        self.focus.assert_called_once()

    def test_failed_manual_focus_disarms_timer(self):
        self.focus.return_value = False
        self.actions[1] = lambda: self.buttons["OK"]()
        self.actions[7] = lambda: self.buttons["No"]()
        self.assertIs(self.popup(), False)
        self.focus.assert_called_once()
