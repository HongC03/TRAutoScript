"""Enter 黑暗森林, ready or host the room, then hold Up with occasional X."""

import random
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_script import afk_template
from event_script import afk_conan as engine
from screen_capture import ScreenCaptureUnavailable
from utils import capture_screen

import cv2
import numpy as np
import pydirectinput as key


IMAGES = engine.BASE_DIR / "scr" / "dark_forest"
X_GAP = (4, 8)
X_HOLD = (1, 3)
POLL = 0.12


def load_image(path):
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"Cannot read detection image {path}")
    return image


def frame():
    return cv2.cvtColor(np.asarray(capture_screen()), cv2.COLOR_RGB2BGR)


def focused():
    return engine.is_game_window(engine.get_active_window())


def find(area, template, threshold=0.86):
    if any(a < b for a, b in zip(area.shape[:2], template.shape[:2])):
        return None
    _, score, _, point = cv2.minMaxLoc(cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED))
    return point if score >= threshold else None


def all_members_ready(image, button):
    """Read the eight badges and lane colours relative to the F10 button.

    The host's lane remains red. Each ready member changes one lane to teal.
    The track narrows above the row of badges, so its centres differ.
    """
    dx, dy = button[0] - 1071, button[1] - 810
    if dx + 74 < 0 or dy + 700 < 0 or dx + 1215 > image.shape[1]:
        return False
    ready = waiting = 0
    for i, x in enumerate((88, 244, 406, 565, 722, 880, 1041, 1201)):
        badge = image[dy+717:dy+740, dx+x-14:dx+x+14]
        # Empty badges are white. Reject partially drawn or obscured slots.
        ink = np.count_nonzero(badge.mean(axis=2) < 180)
        if ink == 0:
            continue
        if ink < 15 or ink > 600:
            return False
        centre = dx + 207 + i * 124
        lane = image[dy+700:dy+709, centre-22:centre+22]
        blue, green, red = np.median(lane, axis=(0, 1))
        if blue > 115 and green > 120 and red < 70:
            ready += 1
        elif red > 95 and green < 65 and blue < 65:
            waiting += 1
        else:
            return False
    return ready >= 1 and waiting == 1


class ForestRoom:
    def __init__(self):
        self.ready = load_image(IMAGES / "ready.png")
        self.master = load_image(IMAGES / "master.png")
        self.progress = load_image(IMAGES / "race.png")
        self.goal = load_image(IMAGES / "goal.png")
        self.sent = set()
        self.finished = False

    def button(self, image):
        h, w = image.shape[:2]
        x, y = max(0, w - 320), max(0, h - 260)
        area = image[y:, x:]
        for name, template in (("f9", self.ready), ("f10", self.master)):
            point = find(area, template)
            if point is not None:
                return name, (point[0] + x, point[1] + y)
        return None, None

    def is_open(self):
        image = frame()
        if self.button(image)[0] is not None:
            self.finished = False
            return True
        # Refocusing during a race skips the room buttons.
        return self.racing(image) and not self.at_goal(image)

    def at_goal(self, image):
        # The progress bar outlasts the GOAL banner while other players finish.
        if find(image[140:420, 320:980], self.goal, 0.78) is not None:
            self.finished = True
            self.sent.clear()
        return self.finished

    def racing(self, image):
        return find(image[-150:, :440], self.progress) is not None

    def action(self, image):
        name, point = self.button(image)
        if name in self.sent:
            return None
        if name == "f10" and not all_members_ready(image, point):
            return None
        return name

    def wait_for_game_start(self, image_path, stop):
        # A fresh entry card can bypass is_open() after the previous GOAL.
        self.finished = False
        start = load_image(image_path)
        previous = None
        while not stop.is_set():
            try:
                image = frame()
                if not focused():
                    previous = None
                elif self.at_goal(image):
                    return False
                elif self.racing(image) or find(image[240:580, 300:980], start) is not None:
                    self.sent.clear()
                    return True
                else:
                    action = self.action(image)
                    if action and action == previous and not stop.is_set() and focused():
                        # F9 toggles. Keep this latch through F3, lost frames and
                        # role changes, even if the button takes time to update.
                        self.sent.add(action)
                        print(f"* Room: pressing {action.upper()} *", flush=True)
                        if key.press(action) is False:
                            raise RuntimeError(f"Windows rejected {action}")
                    previous = action
            except ScreenCaptureUnavailable:
                previous = None
            stop.wait(POLL)
        return False

    def play(self, stop):
        """Hold Up until GOAL or loss of the race HUD. Never replay manual steering."""
        held = set()

        def down(button):
            held.add(button)
            if key.keyDown(button, _pause=False) is False:
                raise RuntimeError(f"Windows rejected {button} down")

        def up(button):
            if button in held:
                if key.keyUp(button, _pause=False) is False:
                    raise RuntimeError(f"Windows rejected {button} up")
                held.remove(button)

        if stop.is_set() or not focused():
            return
        try:
            down("up")
            now = time.monotonic()
            next_x = now + random.uniform(*X_GAP)
            # The START! banner leads the progress bar by about a second.
            hud_deadline = now + 2
            while not stop.is_set():
                if not focused():
                    # Focus can leave and return between supervisor polls.
                    up("x")
                    up("up")
                    stop.wait(POLL)
                    continue
                image = frame()
                if self.at_goal(image):
                    return
                now = time.monotonic()
                if self.racing(image):
                    hud_deadline = now + 0.5
                    if "up" not in held and not stop.is_set() and focused():
                        down("up")
                        next_x = now + random.uniform(*X_GAP)
                elif now >= hud_deadline:
                    return
                if "up" not in held:
                    stop.wait(POLL)
                    continue
                if now >= next_x:
                    if "x" in held:
                        up("x")
                        next_x = now + random.uniform(*X_GAP)
                    elif not stop.is_set() and focused():
                        down("x")
                        next_x = now + random.uniform(*X_HOLD)
                stop.wait(min(POLL, max(0, next_x - now)))
        except ScreenCaptureUnavailable:
            return
        finally:
            try:
                up("x")
            finally:
                up("up")


def main(argv=None):
    room = ForestRoom()
    return afk_template.main(
        argv, behavior=room.play, room=room, workflow="off",
        target_image="dark_forest/enter.png", game_start_image="dark_forest/start.png",
        match_end_image="dark_forest/results.png",
        stats_path=engine.BASE_DIR / "dark_forest_stats.json",
    )


if __name__ == "__main__":
    sys.exit(main())
