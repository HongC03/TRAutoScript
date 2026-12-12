"""Remind the user when Farm is due and run it after confirmation."""

import math
import time
from threading import Event

from pygetwindow import PyGetWindowException

from event_script import afk_conan
from event_script.farm_automation import get_tales_runner_window
from screen_capture import GameScreenCapture
from utils import use_screen_capture


SCHEDULE_CHECK_SECONDS = 5


def read_next_farm_at(stats_path):
    next_farm_at = afk_conan.PersistentConanStats(stats_path).next_farm_at()
    if next_farm_at is not None and math.isfinite(next_farm_at):
        return next_farm_at
    return None


def wait_until_farm_due(stats_path, stop_event):
    last_reported_due = object()
    while not stop_event.is_set():
        next_farm_at = read_next_farm_at(stats_path)
        remaining = None if next_farm_at is None else next_farm_at - time.time()
        if remaining is not None and remaining <= 0:
            return True
        if next_farm_at != last_reported_due:
            if remaining is None:
                print(f"* Waiting for next_farm_at in {stats_path.name} *", flush=True)
            else:
                print(f"* Farm reminder in {remaining / 60:.1f} minutes *", flush=True)
            last_reported_due = next_farm_at
        wait_time = SCHEDULE_CHECK_SECONDS if remaining is None else min(
            remaining, SCHEDULE_CHECK_SECONDS,
        )
        stop_event.wait(wait_time)
    return False


def run_farm_reminder(stats_path, *, stop_event=None):
    """Use the saved Farm schedule without starting any AFK task."""
    if stop_event is None:
        stop_event = Event()
    while wait_until_farm_due(stats_path, stop_event):
        approved = confirm_farm_run(stats_path, stop_event)
        if approved is False:
            return 0
        if approved is None:
            continue
        next_farm_at = read_next_farm_at(stats_path)
        if next_farm_at is None or next_farm_at > time.time():
            continue
        if stop_event.is_set():
            return 0
        if not afk_conan.is_game_window(afk_conan.get_active_window()):
            continue

        with use_screen_capture(GameScreenCapture(get_tales_runner_window)):
            completed = afk_conan.run_farm_workflow(stop_event=stop_event)
        if not completed:
            return 0 if stop_event.is_set() else 1
        afk_conan.schedule_next_farm_run(afk_conan.PersistentConanStats(stats_path))
    return 0


def focus_tales_runner(game_window, stop_event):
    """Restore the game if minimized and wait for Windows to give it focus."""
    try:
        if game_window.isMinimized:
            game_window.restore()
        if not game_window.isActive:
            game_window.activate()
    except PyGetWindowException:
        # Restoring the window may still have requested activation.
        pass

    deadline = time.monotonic() + 1
    while not game_window.isActive:
        if time.monotonic() >= deadline or stop_event.wait(0.05):
            return False
    return not stop_event.is_set()


def confirm_farm_run(stats_path, stop_event):
    """Return True after focusing the game, False to exit, or None to wait again."""
    import tkinter as tk

    if stop_event.is_set():
        return False

    awaiting_answer = object()
    decision = awaiting_answer

    def choose(approved):
        nonlocal decision
        decision = approved

    def approve():
        if stop_event.is_set():
            choose(False)
            return
        next_farm_at = read_next_farm_at(stats_path)
        if next_farm_at is None or next_farm_at > time.time():
            choose(None)
            return
        game_window = get_tales_runner_window()
        if game_window is None:
            message.configure(text="Open Tales Runner, then click OK.")
        elif focus_tales_runner(game_window, stop_event):
            choose(True)
        else:
            message.configure(text="Could not focus Tales Runner. Click OK to try again.")

    window = tk.Tk()
    try:
        background = "#181a20"
        foreground = "#f4f5f7"
        window.title("Farm reminder")
        window.configure(bg=background, padx=24, pady=20)
        window.resizable(False, False)
        window.attributes("-topmost", True)
        window.protocol("WM_DELETE_WINDOW", lambda: choose(False))
        window.bind("<Escape>", lambda _event: choose(False))

        message = tk.Label(
            window, text="Farm is due. Run it now?\nOpen Tales Runner before clicking OK.",
            bg=background, fg=foreground, justify="left",
        )
        message.pack(anchor="w")
        buttons = tk.Frame(window, bg=background)
        buttons.pack(anchor="e", pady=(16, 0))
        button_style = {
            "width": 8, "bg": "#2c303a", "fg": foreground,
            "activebackground": "#3d4453", "activeforeground": foreground,
        }
        tk.Button(buttons, text="OK", command=approve, **button_style).pack(
            side="left",
        )
        no_button = tk.Button(buttons, text="No", command=lambda: choose(False), **button_style)
        no_button.pack(side="left", padx=(8, 0))
        no_button.focus_set()

        while decision is awaiting_answer and not stop_event.is_set():
            window.update()
            if decision is awaiting_answer:
                stop_event.wait(0.05)
        return False if stop_event.is_set() else decision
    finally:
        window.destroy()
