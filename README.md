# TRAutoScript

Standalone Tales Runner automation project extracted from TRAuto. It contains the Up and X AFK automation (`afk_three_knight`), its shared task and Telegram engine, game supervision, Three Knight coupon and farm workflows, and the image templates those flows use.

## Setup

Use Windows with Python 3.10 or newer. From this folder, create and activate a virtual environment, then install dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

Optional Telegram control uses `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Copy `.env.example` to `.env` and fill in your own values. Without these values the automation still runs, but Telegram commands are disabled. Do not commit `.env`.

## Run

From the project root:

```powershell
py -m event_script.afk_three_knight
```

The default task trigger is `scr/mcr30.png`, the match-end template is `scr/conan_end.png`, and Farm runs on its schedule. To use a different trigger image:

```powershell
py -m event_script.afk_three_knight --target-image your_task.png
```

Use an image path relative to `scr/` or an absolute path. Select `--workflow coupon` to schedule coupon redemption. Press F3 to turn automation off or start it again. Use `--toggle-hotkey` to choose another key. Run `py -m event_script.afk_three_knight --help` to see all options.

For manual confirmation, select **Farm Reminder** in PyCharm or run this command.

```powershell
python -m event_script.afk_mcj --workflow farm-confirm
```

To start Farm automatically if you leave the popup unanswered for **5 seconds**, select **afk_farm_confirm_auto** in PyCharm or run this command.

```powershell
python -m event_script.afk_mcj --workflow farm-confirm --farm-auto-confirm
```

Both modes read `next_farm_at` from `mcj_stats.json` and show a popup when Farm is due. If the timestamp is missing, the reminder waits for it. Click **OK** to start immediately. Click **No**, press **Esc**, or close the popup to exit without changing the schedule. If the reminder cannot find or focus Tales Runner, open the game and click **OK** to retry. The countdown does not repeat while waiting for a retry.

The PyCharm Run console shows timestamped messages for the schedule, popup response, game focus, and run result. After a successful run, the reminder saves the next Farm time and waits for it. Run only one reminder at a time.

To use a different Three Knight point coupon template, set `--three-knight-point-image` to a filename under `scr/` or an absolute image path:

```powershell
py -m event_script.afk_three_knight --three-knight-point-image three_knight_point_alt.png
```

Set the repeat interval in minutes with `--three-knight-coupon-interval-minutes` (for example, `--three-knight-coupon-interval-minutes 5` for five minutes). Use `0` to disable repeats.

The game must be open and the Windows desktop session unlocked. `game_supervisor.py` can also launch/restart Tales Runner when configured with credentials in a local `autoPWD.txt` containing `account=...` and `password=...`; keep that file private. The launcher shortcut is expected at `C:\Users\Public\Desktop\TalesRunner.lnk`.

Run, farm, and coupon workflow statistics are stored together in `three_knight_coupon_stats.json`. The `last_coupon_workflow_completed_at` field records the last successful coupon workflow; use `--stats-path` to change the file location. Farm click positions are in `farm_click_positions.json` and can be adjusted for your game window layout.

## Excavation (外傳：悲嘆挖掘)

Open the event board in Tales Runner and close any popups. Keep the game UI at the scale shown in the recording (1280 × 960 game area). From the project root, check the detected ticket count and remaining digs without moving the mouse or clicking.

```powershell
.\.venv\Scripts\python.exe -m event_script.外傳悲嘆挖掘 --check
```

To spend the available tickets, select **Excavation** in PyCharm or run the command below. Switch back to the game within 15 seconds. Leave the window focused and stationary. Press **F8** to stop early.

```powershell
.\.venv\Scripts\python.exe -m event_script.外傳悲嘆挖掘
```

The script selects the first covered square in reading order and confirms one ticket per dig. When a board is exhausted and tickets remain, it collects available rewards, closes the item dialogs and advances to the next board. With zero tickets, including at startup or partway through a board, it clicks **領取獎勵** once and exits. A grey button may give no reward. Any final reward dialogs stay open.

The script stops if focus or window position changes, or if the expected screen and counters do not appear within 15 seconds. Check the screen before restarting. Recognition templates are under `scr/excavation/`.

## MCJ dance automation

MCJ uses the Three Knight task trigger, game supervision, match tracking, and F3 toggle. It reads the instructor's dance moves and sends the matching arrow keys.

Tales Runner can run on any monitor. MCJ checks the window position on each capture and uses desktop coordinates for button clicks and Farm Shift-clicks. Keep the game visible and focused. To move it during a Farm run, pause with **F3**, move the window, then press **F3** again.

```powershell
python -m event_script.afk_mcj --debug
```

Use `--workflow farm` to enable scheduled farm runs or `--workflow coupon` to schedule coupon redemption at match end. The default, `--workflow off`, runs MCJ with scheduled workflows disabled.

MCJ looks for the “和MCJ一起跳舞！” card using `scr/mcj_dance.png`. Use `--target-image` to override it. Use `--dry-run --debug` to inspect the detected poses without sending arrows. The shared task flow still runs in this mode. See **Arrow Dance** below to test the detector against a recording. MCJ stores its statistics in `mcj_stats.json` by default.

Add `--record` to save a 60 FPS MP4 of the Tales Runner window in `Videos\Screen Recordings`. Recording begins when the game window becomes available, continues while automation is toggled off with **F3**, and pauses while the game is minimized or unavailable. The recorder uses Windows Graphics Capture and repeats the last image when the game supplies frames below 60 FPS. Keep Tales Runner in front if the console reports a fallback to foreground capture. Press **Ctrl+C** to close MCJ and finalize the video-only MP4. The console prints the file path for replay in Arrow Dance. Force-closing the process can leave the MP4 unreadable.

## Arrow Dance

Preview the detector on a recording:

```powershell
python -m event_script.afk_arrow_dance --video "C:\path\to\recording.mp4" --debug
```

The detector automatically recognizes the orange, blue, and pink instructors. The resizable debug window shows the capture regions, round status, closest pose match, frame rate, last tap, and recent log messages. In video mode, press **Space** to pause or resume, **N** to step while paused, and **Q** to quit. Omit `--debug` to scan the recording as fast as possible and print the recognition times.

For live play, launch the command below and focus Tales Runner before the next round. The script taps the matching arrow as soon as it recognizes each new pose. If the active round has no recognized pose after 0.85 seconds, it taps one random arrow and marks it as a guess. Press **F8** to stop.

```powershell
python -m event_script.afk_arrow_dance --play --debug
```

Omit `--play` to test live detection without sending keys. The detector is calibrated to the recording's framing. If the debug boxes are misaligned, use `--crop X Y WIDTH HEIGHT` in source pixels to trim the captured window or video to match the recording. Consecutive identical poses require a visible break so the script can count them separately.
