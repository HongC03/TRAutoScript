"""Run the real match loop with simulated game screens and no desktop input."""

import unittest
from threading import Event
from unittest.mock import Mock, patch

from event_script import afk_template as template
from event_script import afk_conan as engine


class MatchTemplateTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.args = template.parse_args([
            "--target-image", "mcj_dance.png", "--game-start-image", "mcr30.png",
        ])
        self.mock("telegram_is_configured", return_value=False)
        self.mock("load_dotenv_file")
        self.mock("clear_expired_prompt", return_value=True)
        self.mock("LOOP_INTERVAL", new=0.001)
        self.mock("MATCH_END_WAIT_SECONDS", new=0)
        self.mock("autoPressButton")
        self.mock("get_active_window")
        self.mock("is_game_window", return_value=True)
        self.start_image = self.enter_context(patch.object(template, "locate_on_screen"))
        self.stats = self.mock("PersistentConanStats").return_value
        self.stats.next_farm_at.return_value = None
        self.game = self.mock("GameSupervisor").from_config.return_value
        self.game.ensure_ready.return_value = "ready"
        self.enter = self.mock("triggerIfDetected")
        self.end = self.mock("is_match_end_visible")
        self.farm = self.mock("run_farm_workflow")
        self.enter_context(patch("builtins.print"))

    def enter_context(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def mock(self, name, **options):
        return self.enter_context(patch.object(engine, name, **options))

    def test_refocus_replaces_stale_pause_message_and_rechecks_room(self):
        room = Mock()
        room.is_open.return_value = True
        self.end.return_value = False
        self.game.ensure_ready.side_effect = ["not_focused", "not_focused", "ready"]
        room.wait_for_game_start.side_effect = lambda image, stop: self.stop.set()
        with patch("builtins.print") as output:
            template.run_automation(self.args, self.stop, Mock(), room)
        room.is_open.assert_called_once()
        messages = [str(c.args[0]) for c in output.call_args_list]
        self.assertIn("已恢復", messages[-1], messages)
        self.assertEqual(sum("not_focused" in m for m in messages), 1)

    def test_delayed_activation_does_not_switch_away_from_game(self):
        window = Mock(isMinimized=False)
        window.activate.side_effect = engine.gw.PyGetWindowException("activation pending")
        type(window).isActive = property(lambda _: window.activate.called)
        engine.is_game_window.return_value = False
        self.game.ensure_ready.side_effect = self.stop.set
        with patch("game_supervisor.keyboard.send") as send:
            template.run_automation(self.args, self.stop, Mock())
            focus = engine.GameSupervisor.from_config.call_args.kwargs["focus_game_window"]
            self.stop.clear()
            self.assertTrue(focus(window))
            send.assert_not_called()

    def test_missing_image_fails_before_registration_or_input(self):
        with patch.object(template, "run_with_toggle") as toggle, patch("sys.stderr"):
            for args in (
                ["--target-image", "missing-test-button.png"],
                ["--target-image", "mcj_dance.png", "--game-start-image", "missing-cue.png"],
            ):
                with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                    template.main(args)
                self.assertEqual(error.exception.code, 2)
        toggle.assert_not_called()
        self.enter.assert_not_called()

    def test_farm_reminder_needs_no_match_images(self):
        args = template.parse_args(["--workflow", "farm-confirm", "--farm-auto-confirm"])
        with patch("event_script.farm_reminder.run_farm_reminder") as reminder:
            template.run_automation(args, self.stop, Mock())
        reminder.assert_called_once_with(template.STATS_PATH, stop_event=self.stop, auto_confirm=True)
        self.game.ensure_ready.assert_not_called()

    def test_waits_for_enter_and_runs_once_per_match(self):
        calls = []
        played = Event()

        def play(stop):
            calls.append((self.enter.call_count, self.start_image.call_count))
            played.set()

        def end_visible(profile):
            tick = self.end.call_count
            if tick in (3, 7):
                self.assertTrue(played.wait(1))
                played.clear()
            if tick == 7:
                self.stop.set()
            self.assertLessEqual(tick, 7)
            return tick in (4, 5, 7)

        self.enter.side_effect = [False, True, True]
        self.start_image.side_effect = [None, (0, 0, 20, 20), (5, 5, 20, 20)]
        self.end.side_effect = end_visible
        template.run_automation(self.args, self.stop, play)
        self.assertEqual(calls, [(2, 2), (3, 3)])
        self.start_image.assert_called_with(
            engine.BASE_DIR / "scr" / "mcr30.png", confidence=engine.MATCH_CONFIDENCE,
        )
        self.assertEqual(self.stats.record_match_finished.call_count, 2)
        self.stats.record_next_farm_at.assert_called_once()
        self.farm.assert_not_called()
        engine.autoPressButton.assert_not_called()

    def test_end_before_start_cancels_detection_without_playing(self):
        checked = Event()
        play = Mock()

        def no_cue(*args, **kwargs):
            checked.set()
            return None

        def end_visible(profile):
            if self.end.call_count == 1:
                return False
            self.assertTrue(checked.wait(1))
            if self.end.call_count == 3:
                self.stop.set()
            return True

        self.enter.return_value = True
        self.start_image.side_effect = no_cue
        self.end.side_effect = end_visible
        template.run_automation(self.args, self.stop, play)
        play.assert_not_called()
        self.enter.assert_called_once()
        self.stats.record_match_finished.assert_called_once()

    def test_focus_and_capture_must_recover_before_start(self):
        self.start_image.side_effect = [
            template.ScreenCaptureUnavailable(), (0, 0, 20, 20), (0, 0, 20, 20),
        ]
        engine.is_game_window.side_effect = [False, True]
        self.assertTrue(template.wait_for_game_start(self.args.game_start_image, self.stop))
        self.assertEqual(self.start_image.call_count, 3)

    def test_stops_action_before_due_farm(self):
        started = Event()
        finished = Event()

        def play(stop):
            started.set()
            if stop.wait(5):
                finished.set()

        def end_visible(profile):
            if self.end.call_count == 1:
                return False
            self.assertTrue(started.wait(1))
            self.assertLessEqual(self.end.call_count, 2)
            return True

        def farm(**kwargs):
            self.assertTrue(finished.is_set())
            self.stop.set()

        self.mock("mark_farm_workflow_pending_if_enabled", return_value=True)
        self.enter.return_value = True
        self.end.side_effect = end_visible
        self.farm.side_effect = farm
        template.run_automation(self.args, self.stop, play)
        self.farm.assert_called_once()

    def test_action_error_stops_and_propagates(self):
        self.enter.return_value = True
        self.end.return_value = False
        play = Mock(side_effect=ValueError("action failed"))
        with self.assertRaisesRegex(ValueError, "action failed"):
            template.run_automation(self.args, self.stop, play)
        play.assert_called_once()
        self.assertTrue(self.stop.is_set())

    def test_pause_and_shutdown_cancel_match_wait(self):
        for signal in range(3):
            with self.subTest(signal=signal):
                events = [Event(), Event(), Event()]
                stop = template.MatchStop(*events)
                self.assertFalse(stop.wait(0))
                events[signal].set()
                self.assertTrue(stop.wait(0.1))

    def test_existing_profiles_still_start_input_before_enter(self):
        started = Event()

        def play(input_stop, pause, run_stop):
            started.set()
            input_stop.wait(1)

        def no_enter(*args, **kwargs):
            self.assertTrue(started.wait(1))
            self.stop.set()
            return False

        self.enter.side_effect = no_enter
        self.end.return_value = False
        template.run_task_flow(self.args, stop_event=self.stop, input_worker=play)
        self.enter.assert_called_once()
