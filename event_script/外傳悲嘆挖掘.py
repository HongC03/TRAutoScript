"""Automate 外傳：悲嘆挖掘 from the open event board in Tales Runner."""

import argparse
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import cv2
import numpy as np


ASSETS = Path(__file__).resolve().parents[1] / "scr" / "excavation"
Point = tuple[int, int]


def load(name):
    return cv2.imdecode(np.fromfile(ASSETS / f"{name}.png", np.uint8), cv2.IMREAD_COLOR)


def popup_sizes(template):
    # Dialogs zoom around the middle of the game as they appear.
    return [cv2.resize(template, None, fx=s, fy=s)
            for s in (1, 0.95, 1.05, 0.90, 0.85, 0.80, 0.75, 1.10)]


def popup_visible(region, templates, threshold=0.84):
    return any(cv2.matchTemplate(region, t, cv2.TM_CCOEFF_NORMED).max() >= threshold
               for t in templates)


# The two counters share a 5 x 9 bitmap font with a seven-pixel advance.
DIGITS = np.stack(np.hsplit(load("digits")[:, :, 0] > 128, 10))


def read_count(strip):
    """Read a centered nine-pixel-high strip. Blank or ambiguous is never zero."""
    red = strip[:, :, 2]
    if red.max() < 100:
        return None
    # Both white and low-count red digits stand out in the red channel.
    # In compressed recordings only luminance preserves the thin red strokes.
    if red.max() < 180:
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        mid = strip.shape[1] // 2
        if np.any(red[:, :mid-4] > 100) or np.any(red[:, mid+5:] > 100):
            return None
        glyph = gray[:, mid-2:mid+3]
        scores = [cv2.matchTemplate(glyph, d.astype(np.uint8), cv2.TM_CCOEFF_NORMED)[0, 0]
                  for d in DIGITS]
        if max(scores) >= 0.70 and max(scores) - sorted(scores)[-2] >= 0.10:
            return int(np.argmax(scores))
    ink = red > (float(np.median(red)) + int(red.max())) / 2
    columns = np.flatnonzero(ink.any(axis=0))
    if not len(columns):
        return None
    length = (int(columns[-1] - columns[0]) + 7) // 7
    start = strip.shape[1] // 2 - (7 * length) // 2 + 1
    if start < 0 or start + 7 * length - 2 > strip.shape[1]:
        return None
    value = 0
    for index in range(length):
        x = start + index * 7
        errors = np.count_nonzero(DIGITS != ink[:, x:x + 5], axis=(1, 2))
        digit = int(errors.argmin())
        if errors[digit] > 3 or np.partition(errors, 1)[1] - errors[digit] < 2:
            return None
        if index == 0 and length > 1 and digit == 0:
            return None
        value = value * 10 + digit
    return value


@dataclass(frozen=True)
class View:
    tickets: int
    digs: int
    screen: str
    claimable: bool = False
    cell: Point | None = None


class Detector:
    """Locate the fixed-size panel independently of window borders and position."""

    def __init__(self):
        self.title = cv2.cvtColor(load("title"), cv2.COLOR_BGR2GRAY)
        prompt = load("spend")
        self.spend = popup_sizes(prompt)
        self.ticket_text = popup_sizes(prompt[:54, 17:160])
        self.result = popup_sizes(load("result")[:51])
        self.templates = {name: load(name) for name in (
            "tickets", "claim", "claimed", "next",
        )}

    def detect(self, frame):
        height, width = frame.shape[:2]
        if height < 650 or width < 800:
            return None
        # The title is 287 pixels from the panel's left edge and 21 from its top.
        region = frame[21:height - 650 + 67, 287:width - 800 + 515]
        gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(gray, self.title, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < 0.90:
            return None
        panel = frame[y:y + 650, x:x + 800]
        view = self.inspect(panel)
        return ((x, y), view) if view else None

    def inspect(self, panel):
        def matches(name, x, y, threshold=0.88):
            template = self.templates[name]
            h, w = template.shape[:2]
            # Live controls can round a pixel away from the recorded layout.
            area = panel[y-1:y+h+1, x-1:x+w+1]
            score = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED).max()
            return bool(score >= threshold)

        if not matches("tickets", 543, 93):
            return None
        tickets = read_count(panel[101:110, 674:771])
        if tickets is None:
            # Odd-length ticket counts are centered one pixel further left.
            tickets = read_count(panel[101:110, 673:770])
        digs = read_count(panel[202:211, 130:193])
        if tickets is None or digs is None or digs > 10:
            return None
        if popup_visible(panel[265:378, 300:500], self.spend):
            # The game reuses the same Yes/No layout for unrelated actions.
            message = panel[265:338, 315:490]
            if popup_visible(message, self.ticket_text, 0.67):
                return View(tickets, digs, "spend")
            return None
        if popup_visible(panel[405:524, 330:470], self.result):
            return View(tickets, digs, "result")

        claimable = matches("claim", 595, 584, 0.76)
        if not claimable and not matches("claimed", 595, 584, 0.82):
            return None
        if digs == 0 and tickets > 0:
            blue, _, red = panel[194:217, 475:497].mean(axis=(0, 1))
            if red - blue < 80 or not matches("next", 470, 191, 0.70):
                return None

        # Only intact parchment squares are clickable. Reject covered boards,
        # flashes, and transitions by cross-checking the full 7 x 7 grid.
        paper = cv2.inRange(panel, (105, 145, 178), (185, 211, 236))
        cells = [
            (x, y) for y in range(257, 606, 58) for x in range(71, 456, 64)
            if cv2.countNonZero(paper[y-20:y+20, x-24:x+24]) > 0.70 * 40 * 48
        ]
        if len(cells) != 49 - (10 - digs):
            return None
        return View(tickets, digs, "board", claimable, cells[0])


@dataclass(frozen=True)
class Action:
    label: str
    point: Point


YES = Action("使用一張挖掘券", (360, 352))
OK = Action("確認物品", (400, 475))
CLAIM = Action("領取獎勵", (655, 605))
NEXT = Action("前往遺跡", (486, 206))


class Excavation:
    """Issue each click once and require evidence of the expected transition."""

    def __init__(self):
        self.phase = "board"
        self.expected = None
        self.reward_dialogs = 0

    def step(self, view: View) -> Action | None:
        if self.phase == "done":
            return None
        counts = (view.tickets, view.digs)
        if self.expected is not None and counts != self.expected:
            return None

        if self.phase == "spend":
            if view.screen != "spend":
                return None
            self.expected = (view.tickets - 1, view.digs - 1)
            self.phase = "result"
            return YES
        if self.phase == "result":
            if view.screen != "result":
                return None
            self.phase = "board"
            return OK
        if self.phase == "rewards":
            if view.screen == "result" and self.reward_dialogs < 20:
                self.reward_dialogs += 1
                return OK
            if view.claimable:
                return None
        if view.screen != "board":
            return None

        # Ticket exhaustion takes priority even on the tenth dig. Send the
        # requested final click once, including when the button is grey.
        if view.tickets == 0:
            self.phase = "done"
            return CLAIM
        if view.digs == 0:
            if view.claimable:
                self.phase = "rewards"
                self.reward_dialogs = 0
                self.expected = counts
                return CLAIM
            self.phase = "board"
            self.expected = (view.tickets, 10)
            return NEXT
        if view.cell is not None:
            self.phase = "spend"
            self.expected = counts
            return Action("挖掘", view.cell)
        return None


def run(check):
    # Import screen_capture before PyAutoGUI to preserve per-monitor DPI.
    from screen_capture import GameScreenCapture
    import keyboard
    import pyautogui
    import pygetwindow
    from utils import click_at

    def active_game():
        window = pygetwindow.getActiveWindow()
        if window is not None and window.title.strip() == "Tales Runner":
            return window._hWnd, tuple(window.box)
        return None

    detector = Detector()
    flow = Excavation()
    stop = Event()
    hotkey = keyboard.add_hotkey("f8", stop.set)
    print("請在 15 秒內切換到 Tales Runner 的挖掘畫面。按 F8 停止。", flush=True)
    if check:
        print("只檢查畫面，不會點擊。", flush=True)
    try:
        deadline = time.monotonic() + 15
        previous = game = None
        while not stop.wait(0.07):
            if time.monotonic() > deadline:
                print(f"等候逾時，已停止。步驟={flow.phase}，預期券數及次數={flow.expected}")
                return 1
            current = active_game()
            if game is None:
                if current is None:
                    continue
                game = current
                window = pygetwindow.Win32Window(game[0])
                capture = GameScreenCapture(lambda: window)
            if current != game:
                print("遊戲失去焦點或視窗位置改變，已停止。")
                return 1
            left, top, width, height = game[1]
            image = capture.screenshot(region=(left, top, width, height))
            detection = detector.detect(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR))
            if detection is None or detection != previous:
                previous = detection
                stable_since = time.monotonic()
                continue
            # Let the zoom animation settle before targeting a button.
            if time.monotonic() - stable_since < 0.30:
                continue
            (x, y), view = detection
            action = flow.step(view)
            status = f"持有 {view.tickets} 張券，本版剩餘 {view.digs} 次"
            if check:
                print(f"{status}，畫面={view.screen}，下一步={action.label if action else '等待棋盤'}")
                return 0
            if action is None:
                continue
            if stop.is_set() or active_game() != game:
                print("已取消點擊。")
                return 1
            print(f"{status} → {action.label}", flush=True)
            ox, oy = left + x, top + y
            click_at(ox + action.point[0], oy + action.point[1])
            if flow.phase == "done":
                print("挖掘券已用完，已按一次「領取獎勵」，停止。")
                return 0
            if not stop.is_set() and active_game() == game:
                # Keep the in-game cursor off the counters and popup buttons.
                pyautogui.moveTo(ox + 512, oy + 580, _pause=False)
            previous = None
            deadline = time.monotonic() + 15
        print("已按 F8 停止。")
        return 0
    finally:
        keyboard.remove_hotkey(hotkey)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只讀取畫面，不移動滑鼠或點擊")
    try:
        return run(parser.parse_args().check)
    except (KeyboardInterrupt, OSError) as error:
        print(f"挖掘已停止。{error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
