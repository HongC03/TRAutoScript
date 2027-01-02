"""Exercise room decisions and movement with local images and simulated input."""

import unittest
from threading import Event
from unittest.mock import Mock, call, patch

import numpy as np

from event_script import afk_dark_forest as forest


class ForestTests(unittest.TestCase):
    def setUp(self):
        self.room = forest.ForestRoom()
        self.image = np.full((992, 1282, 3), 240, dtype=np.uint8)
        self.key = self.replace("key")
        self.frame = self.replace("frame", return_value=self.image)
        self.focus = self.replace("focused", return_value=True)

    def replace(self, name, **options):
        p = patch.object(forest, name, **options)
        self.addCleanup(p.stop)
        return p.start()

    def player(self, index, ready=False):
        x = (88, 244, 406, 565, 722, 880, 1041, 1201)[index]
        self.image[720:736, x-8:x+8] = 75
        lane = 207 + 124 * index
        self.image[700:709, lane-22:lane+22] = (160, 170, 15) if ready else (0, 0, 138)

    def test_default_run_disables_farm_in_shared_engine(self):
        with patch.object(forest.afk_template, "run_with_toggle", side_effect=lambda run, **kw: run(Event())), \
             patch.object(forest.engine, "main") as engine:
            forest.main([])
        self.assertIs(engine.call_args.kwargs["farm_workflow_enabled"], False)

    def test_master_requires_company_and_every_member_ready(self):
        self.image[810:883, 1071:1249] = self.room.master
        self.player(3)
        self.assertIsNone(self.room.action(self.image))
        self.player(4)
        self.assertIsNone(self.room.action(self.image))
        self.player(4, True)
        self.assertEqual(self.room.action(self.image), "f10")
        self.player(7)
        self.assertIsNone(self.room.action(self.image))
        self.player(7, True)
        self.assertEqual(self.room.action(self.image), "f10")
        self.image[700:709, 680:726] = 200
        self.assertIsNone(self.room.action(self.image))

    def test_member_does_not_toggle_ready_off_on_repeated_frames_or_pause(self):
        self.image[810:883, 1071:1249] = self.room.ready
        self.assertTrue(self.room.is_open())
        start = forest.IMAGES / "start.png"
        race = self.image.copy()
        race[918:946, 223:298] = self.room.progress
        stop = Event()
        stop.wait = Mock(side_effect=lambda timeout: stop.set() if stop.wait.call_count == 3 else None)
        self.assertFalse(self.room.wait_for_game_start(start, stop))
        self.key.press.assert_called_once_with("f9")
        self.frame.side_effect = [self.image, self.image, race]
        self.assertTrue(self.room.wait_for_game_start(start, Event()))
        self.key.press.assert_called_once_with("f9")
        self.assertEqual(self.room.action(self.image), "f9")

    def test_master_waits_for_stable_readiness_then_race_banner(self):
        self.image[810:883, 1071:1249] = self.room.master
        self.player(3)
        self.player(4, True)
        race = np.zeros_like(self.image)
        start = forest.IMAGES / "start.png"
        race[363:454, 476:826] = forest.load_image(start)
        self.frame.side_effect = [self.image, np.zeros_like(self.image), self.image,
                                  self.image, self.image, race]
        self.key.press.side_effect = lambda name: self.assertEqual(self.frame.call_count, 4)
        self.assertTrue(self.room.wait_for_game_start(start, Mock(is_set=lambda: False)))
        self.key.press.assert_called_once_with("f10")
        self.key.keyDown.assert_not_called()

    def test_x_timing_and_goal_release(self):
        self.image[918:946, 223:298] = self.room.progress
        goal = self.image.copy()
        goal[228:330, 472:810] = self.room.goal
        self.frame.side_effect = [self.image] * 5 + [goal]
        self.replace("time").monotonic.side_effect = [0, 3, 4, 5, 7, 15]
        rng = self.replace("random")
        rng.uniform.side_effect = [4, 3, 8, 1]
        self.room.play(Mock(is_set=lambda: False))
        self.assertEqual(rng.uniform.call_args_list, [
            call(4, 8), call(1, 3), call(4, 8), call(1, 3),
        ])
        self.assertEqual(self.key.method_calls, [
            call.keyDown("up", _pause=False), call.keyDown("x", _pause=False),
            call.keyUp("x", _pause=False), call.keyDown("x", _pause=False),
            call.keyUp("x", _pause=False), call.keyUp("up", _pause=False),
        ])

    def test_capture_loss_releases_up(self):
        self.frame.side_effect = forest.ScreenCaptureUnavailable()
        self.room.play(Event())
        self.key.keyUp.assert_called_once_with("up", _pause=False)

    def test_refocus_recognizes_race_but_not_completed_race(self):
        self.image[918:946, 223:298] = self.room.progress
        self.assertTrue(self.room.is_open())
        self.image[228:330, 472:810] = self.room.goal
        self.assertFalse(self.room.is_open())
        self.image[228:330, 472:810] = 0
        self.assertFalse(self.room.is_open())

    def test_short_focus_loss_releases_then_resumes_in_same_race(self):
        self.image[918:946, 223:298] = self.room.progress
        stop = Event()
        def tick(seconds):
            self.focus.return_value = stop.wait.call_count != 1
            if stop.wait.call_count >= 3:
                stop.set()
        stop.wait = Mock(side_effect=tick)
        self.room.play(stop)
        self.assertEqual(self.key.method_calls, [
            call.keyDown("up", _pause=False), call.keyUp("up", _pause=False),
            call.keyDown("up", _pause=False), call.keyUp("up", _pause=False),
        ])

    def test_no_movement_without_focus(self):
        self.focus.return_value = False
        self.room.play(Event())
        self.key.keyDown.assert_not_called()
