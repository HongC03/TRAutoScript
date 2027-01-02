"""Run the shared match and Farm workflow with a replaceable match action."""

import argparse
import sys
import time
from contextlib import nullcontext
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from screen_capture import ScreenCaptureUnavailable  # Set DPI before PyAutoGUI loads.
from event_script import afk_conan
from event_script.afk_three_knight import TOGGLE_HOTKEY, add_task_arguments, run_task_flow
from event_script.automation_toggle import run_with_toggle
from event_script.farm_reminder import focus_tales_runner
from utils import locate_on_screen


# 1. Save both crops under scr/ or override them on the command line.
TARGET_IMAGE_NAME = "enter_button.png"
GAME_START_IMAGE_NAME = "game_start.png"  # A cue visible only when play begins.


# 2. Replace this function or pass your own function to main(behavior=...).
def after_game_start(stop):
    """Run once per match. Use stop.wait(seconds) for interruptible delays.

    For repeated actions, loop while not stop.is_set() and release any held
    keys in a finally block. Returning ends only this match's action.
    """
    print("* Game start detected. No match behavior configured. *", flush=True)


STATS_PATH = afk_conan.BASE_DIR / "afk_template_stats.json"
START_POLL_SECONDS = 0.1


class MatchStop:
    """Combine the match, Telegram pause and automation stop signals."""

    def __init__(self, match_stop, pause, run_stop):
        self.match_stop = match_stop
        self.pause = pause
        self.run_stop = run_stop

    def is_set(self):
        return self.match_stop.is_set() or self.pause.is_set() or self.run_stop.is_set()

    def wait(self, seconds):
        deadline = time.monotonic() + seconds
        while not self.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self.match_stop.wait(min(remaining, 0.05))
        return True


def wait_for_game_start(image, stop):
    """Watch for a short start cue without blocking the shared match loop."""
    print(f"* Enter clicked. Waiting for {image.name}. *", flush=True)
    while not stop.is_set():
        try:
            if locate_on_screen(image, confidence=afk_conan.MATCH_CONFIDENCE) is not None:
                if afk_conan.is_game_window(afk_conan.get_active_window()):
                    return True
        except ScreenCaptureUnavailable:
            # A display transition can briefly leave the game without a frame.
            pass
        stop.wait(START_POLL_SECONDS)
    return False


def run_automation(args, stop_event, behavior, room=None):
    if args.workflow == "farm-confirm":
        from event_script.farm_reminder import run_farm_reminder

        return run_farm_reminder(
            args.stats_path, stop_event=stop_event, auto_confirm=args.farm_auto_confirm,
        )

    worker_error = None
    wait_for_start = room.wait_for_game_start if room else wait_for_game_start

    def play(match_stop, pause, run_stop):
        nonlocal worker_error
        stop = MatchStop(match_stop, pause, run_stop)
        try:
            if wait_for_start(args.game_start_image, stop) and not stop.is_set():
                behavior(stop)
        except Exception as error:
            worker_error = error
            run_stop.set()

    result = run_task_flow(
        args, stop_event=stop_event, input_worker=play, input_per_match=True,
        focus_game_window=lambda window: focus_tales_runner(window, stop_event),
        in_room=room.is_open if room else None,
    )
    if worker_error is not None:
        raise worker_error
    return result


def parse_args(argv=None, **defaults):
    parser = argparse.ArgumentParser(description=__doc__)
    add_task_arguments(parser, target_image=TARGET_IMAGE_NAME, stats_path=STATS_PATH)
    parser.add_argument(
        "--game-start-image", default=GAME_START_IMAGE_NAME,
        help="In-game start cue relative to scr/ or an absolute path (default: %(default)s).",
    )
    parser.add_argument(
        "--workflow", choices=("farm", "off", "farm-confirm"), default="farm",
        help="Schedule Farm, skip Farm, or run the Farm reminder alone (default: %(default)s).",
    )
    parser.add_argument("--record", action="store_true", help="Record the game window to MP4.")
    parser.add_argument("--toggle-hotkey", default=TOGGLE_HOTKEY,
                        help="Global on/off hotkey (default: %(default)s).")
    parser.set_defaults(**defaults)
    args = parser.parse_args(argv)
    if not args.toggle_hotkey.strip():
        parser.error("--toggle-hotkey must not be empty")
    if args.workflow != "farm-confirm":
        if args.farm_auto_confirm:
            parser.error("--farm-auto-confirm requires --workflow farm-confirm")
        images = afk_conan.BASE_DIR / "scr"
        args.game_start_image = images / args.game_start_image
        for path, option in (
            (images / args.target_image, "--target-image"),
            (args.game_start_image, "--game-start-image"),
            (images / args.match_end_image, "--match-end-image"),
        ):
            if not path.is_file():
                parser.error(f"Save a screenshot crop at {path} or pass {option}.")
    return args


def main(argv=None, *, behavior=after_game_start, room=None, **defaults):
    args = parse_args(argv, **defaults)
    recording = nullcontext()
    if args.record:
        from event_script.window_recording import record_game_window

        recording = record_game_window()
    try:
        with recording:
            return run_with_toggle(
                lambda stop: run_automation(args, stop, behavior, room),
                toggle_hotkey=args.toggle_hotkey,
            )
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
