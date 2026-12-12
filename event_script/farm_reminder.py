"""Run due Farm tasks after manual confirmation or an optional countdown."""

import math
import time
from threading import Event

from pygetwindow import PyGetWindowException

from event_script import afk_conan
from event_script.farm_automation import get_tales_runner_window
from screen_capture import GameScreenCapture
from utils import use_screen_capture


SCHEDULE_CHECK_SECONDS = 5
AUTO_CONFIRM_SECONDS = 5


def log(message):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [Farm] {message}", flush=True)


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
            log("Farm is due. Opening the reminder.")
            return True
        if next_farm_at != last_reported_due:
            if remaining is None:
                log(f"Waiting for a valid next_farm_at in {stats_path.name}.")
            else:
                due = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(next_farm_at))
                log(f"Next reminder at {due} local time (in {remaining / 60:.1f} minutes).")
            last_reported_due = next_farm_at
        wait_time = SCHEDULE_CHECK_SECONDS if remaining is None else min(
            remaining, SCHEDULE_CHECK_SECONDS,
        )
        stop_event.wait(wait_time)
    return False


def run_farm_reminder(stats_path, *, stop_event=None, auto_confirm=False):
    """Use the saved Farm schedule without starting any AFK task."""
    if stop_event is None:
        stop_event = Event()
    mode = f"auto-confirm after {AUTO_CONFIRM_SECONDS}s" if auto_confirm else "manual confirmation"
    log(f"Reminder started with {mode}. Schedule file: {stats_path.resolve()}")
    while wait_until_farm_due(stats_path, stop_event):
        approved = confirm_farm_run(stats_path, stop_event, auto_confirm=auto_confirm)
        if approved is False or stop_event.is_set():
            break
        if approved is None:
            continue
        next_farm_at = read_next_farm_at(stats_path)
        if next_farm_at is None or next_farm_at > time.time():
            log("Schedule changed after confirmation. Skipping this run.")
            continue
        if not afk_conan.is_game_window(afk_conan.get_active_window()):
            log("Tales Runner lost focus. Requesting confirmation again.")
            continue

        if stop_event.is_set():
            break
        log("Tales Runner is active. Starting Farm.")
        started = time.monotonic()
        with use_screen_capture(GameScreenCapture(get_tales_runner_window)):
            completed = afk_conan.run_farm_workflow(stop_event=stop_event)
        elapsed = time.monotonic() - started
        if not completed:
            cancelled = stop_event.is_set()
            outcome = "cancelled" if cancelled else "failed"
            log(f"Farm {outcome} after {elapsed:.1f}s. Schedule unchanged.")
            return 0 if cancelled else 1
        log(f"Farm completed in {elapsed:.1f}s. Scheduling the next run.")
        afk_conan.schedule_next_farm_run(afk_conan.PersistentConanStats(stats_path))
        saved = read_next_farm_at(stats_path)
        if saved is None or saved <= time.time():
            log("No future Farm time was saved. Stopping to prevent a duplicate run.")
            return 1
    log("Reminder stopped.")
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


def confirm_farm_run(stats_path, stop_event, *, auto_confirm=False):
    """Return True after focusing the game, False to exit, or None to wait again."""
    import tkinter as tk

    if stop_event.is_set():
        return False

    awaiting_answer = object()
    decision = awaiting_answer
    deadline = None

    def choose(approved):
        nonlocal decision
        decision = approved

    def decline(reason):
        log(f"{reason}. Leaving the schedule unchanged.")
        choose(False)

    def approve(*, timed_out=False):
        nonlocal deadline
        if stop_event.is_set() or decision is not awaiting_answer:
            return
        deadline = None
        if timed_out:
            log(f"No response after {AUTO_CONFIRM_SECONDS}s. Attempting automatic start.")
        else:
            log("OK clicked. Checking the schedule and game window.")
        next_farm_at = read_next_farm_at(stats_path)
        if next_farm_at is None or next_farm_at > time.time():
            log("Farm is no longer due. Closing the popup.")
            choose(None)
            return
        game_window = get_tales_runner_window()
        if game_window is None:
            log("Tales Runner was not found. Waiting for a manual retry.")
            message.configure(text="Open Tales Runner, then click OK.")
        elif focus_tales_runner(game_window, stop_event):
            choose(True)
        elif not stop_event.is_set():
            log("Could not focus Tales Runner. Waiting for a manual retry.")
            message.configure(text="Could not focus Tales Runner. Click OK to try again.")

    def countdown_text(seconds):
        return f"Farm starts automatically in {seconds}s.\nClick OK to start now or No to cancel."

    window = tk.Tk()
    try:
        background = "#181a20"
        foreground = "#f4f5f7"
        window.title("Farm reminder")
        window.configure(bg=background, padx=24, pady=20)
        window.resizable(False, False)
        window.attributes("-topmost", True)
        window.protocol("WM_DELETE_WINDOW", lambda: decline("Popup closed"))
        window.bind("<Escape>", lambda _event: decline("Escape pressed"))

        prompt = "Farm is due. Run it now?\nOpen Tales Runner before clicking OK."
        if auto_confirm:
            prompt = countdown_text(AUTO_CONFIRM_SECONDS)
        message = tk.Label(
            window, text=prompt,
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
        no_button = tk.Button(buttons, text="No", command=lambda: decline("No clicked"), **button_style)
        no_button.pack(side="left", padx=(8, 0))
        no_button.focus_set()

        if auto_confirm:
            window.update_idletasks()
            seconds_left = AUTO_CONFIRM_SECONDS
            deadline = time.monotonic() + seconds_left
            log(f"Popup open. Automatic start in {seconds_left}s unless cancelled.")
        else:
            log("Popup open. Waiting for a response.")

        while decision is awaiting_answer and not stop_event.is_set():
            window.update()
            if decision is not awaiting_answer or stop_event.is_set():
                break
            if deadline is not None:
                remaining = math.ceil(deadline - time.monotonic())
                if remaining <= 0:
                    approve(timed_out=True)
                elif remaining != seconds_left:
                    seconds_left = remaining
                    message.configure(text=countdown_text(remaining))
            if decision is awaiting_answer:
                stop_event.wait(0.05)
        return False if stop_event.is_set() else decision
    finally:
        window.destroy()
