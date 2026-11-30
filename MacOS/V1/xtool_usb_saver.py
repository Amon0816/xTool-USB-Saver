#!/usr/bin/env python3
"""Save the open xTool Studio project directly to a mounted USB volume (macOS)."""

from __future__ import annotations

import json
import plistlib
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk


APP_TITLE = "xTool USB Saver"
VOLUMES_PATH = Path("/Volumes")
CONFIG_PATH = Path.home() / "Library" / "Application Support" / "xTool USB Saver" / "config.json"
PROJECT_EXTENSION = ".xs"
UPDATE_URL = "https://go.bekloppten.de/xTool-USB-SAVER-github-MacOS-Versionen"


class SaveCancelled(Exception):
    """The save dialog automation was cancelled because its USB target vanished."""


class StudioInactive(Exception):
    """xTool Studio is not frontmost; defer the save without taking focus."""


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(config: dict) -> None:
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def volume_info(path: Path) -> dict:
    """Read a mounted volume's stable identity so it can be found after reconnecting."""
    try:
        result = subprocess.run(
            ["/usr/sbin/diskutil", "info", "-plist", str(path)],
            check=True,
            capture_output=True,
            timeout=4,
        )
        return plistlib.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException):
        return {}


def mounted_volumes() -> list[tuple[Path, dict]]:
    result = []
    try:
        paths = sorted(VOLUMES_PATH.iterdir(), key=lambda item: item.name.casefold())
    except OSError:
        return result
    for path in paths:
        if not path.is_dir() or path.name in {"Macintosh HD", "Macintosh HD - Data"}:
            continue
        info = volume_info(path)
        # /Volumes is the macOS mount point; filter out known system volumes.
        if info.get("MountPoint") and Path(info["MountPoint"]) == path:
            result.append((path, info))
    return result


def safe_base_name(value: str) -> str:
    value = value.strip()
    value = re.sub(r"[/:\\\x00-\x1f]", "-", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value or "xTool-Projekt"


def unused_project_path(volume: Path, base_name: str) -> Path:
    base = safe_base_name(base_name)
    candidate = volume / f"{base}{PROJECT_EXTENSION}"
    index = 2
    while candidate.exists():
        candidate = volume / f"{base}_{index}{PROJECT_EXTENSION}"
        index += 1
    return candidate


def save_open_studio_project(
    folder: Path,
    filename: str,
    expected_title: str | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    """Drive both xTool's save choice and the native macOS save panel."""
    script = r'''on clickLocalSaveButton()
    tell application "System Events"
        tell process "xTool Studio"
            try
                if exists (button "Lokal speichern" of front window) then
                    click button "Lokal speichern" of front window
                    return true
                end if
            end try
            try
                if exists (button "Lokal speichern" of sheet 1 of front window) then
                    click button "Lokal speichern" of sheet 1 of front window
                    return true
                end if
            end try
        end tell
    end tell
    return false
end clickLocalSaveButton

on clickReplaceButton()
    tell application "System Events"
        tell process "xTool Studio"
            try
                if exists (button "Ersetzen" of front window) then
                    click button "Ersetzen" of front window
                    return true
                end if
            end try
            try
                if exists (button "Ersetzen" of sheet 1 of front window) then
                    click button "Ersetzen" of sheet 1 of front window
                    return true
                end if
            end try
        end tell
    end tell
    return false
end clickReplaceButton

on run argv
    set destinationFolder to item 1 of argv
    set destinationName to item 2 of argv
    set expectedTitle to item 3 of argv
    tell application "System Events"
        if not (exists application process "xTool Studio") then return "__STUDIO_INACTIVE__"
        tell process "xTool Studio"
            if frontmost is false then return "__STUDIO_INACTIVE__"
            set currentTitle to name of front window
            if expectedTitle is not "" and currentTitle is expectedTitle then
                keystroke "s" using {command down}
                -- A newly opened project can have the same window title as
                -- the previous one. In that case Cmd+S may still show the
                -- Local/Online choice before opening the Finder save panel.
                set localSaveChosen to false
                repeat 12 times
                    if my clickLocalSaveButton() then
                        set localSaveChosen to true
                        exit repeat
                    end if
                    delay 0.2
                end repeat
                if localSaveChosen is false then return name of front window
                delay 0.8
            else
                keystroke "s" using {command down, shift down}
                -- Wait for xTool's "Projekt speichern" choice. Prefer the
                -- named local button; Enter remains the fallback for versions
                -- where xTool does not expose the button to Accessibility.
                set localSaveChosen to false
                repeat 12 times
                    if my clickLocalSaveButton() then
                        set localSaveChosen to true
                        exit repeat
                    end if
                    delay 0.2
                end repeat
                if localSaveChosen is false then key code 36
                delay 1.0
            end if
            keystroke "g" using {command down, shift down}
            delay 0.4
            keystroke destinationFolder
            key code 36
            delay 0.6
            keystroke "a" using {command down}
            keystroke destinationName
            key code 36
            repeat 10 times
                if my clickReplaceButton() then exit repeat
                delay 0.2
            end repeat
            return name of front window
        end tell
    end tell
end run'''
    process = subprocess.Popen(
        ["/usr/bin/osascript", "-", str(folder), filename, expected_title or ""],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        try:
            stdout, stderr = process.communicate(input=script, timeout=0.25)
        except subprocess.TimeoutExpired:
            while process.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    process.terminate()
                    try:
                        process.communicate(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                    raise SaveCancelled
                time.sleep(0.1)
            stdout, stderr = process.communicate()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, process.args, stdout, stderr)
        if stdout.strip() == "__STUDIO_INACTIVE__":
            raise StudioInactive
        return stdout.strip()
    finally:
        if process.poll() is None:
            process.terminate()


def dismiss_studio_save_dialogs() -> None:
    """Cancel a stranded Finder save panel and its surrounding Studio alert."""
    script = r'''tell application "System Events"
    if exists application process "xTool Studio" then
        tell process "xTool Studio"
            key code 53
            delay 0.25
            key code 53
        end tell
    end if
end tell'''
    try:
        subprocess.run(
            ["/usr/bin/osascript", "-"],
            input=script,
            text=True,
            capture_output=True,
            timeout=4,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def dismiss_after_cancel() -> None:
    time.sleep(0.4)
    dismiss_studio_save_dialogs()


class XToolUSBSaver:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("620x520")
        self.root.resizable(False, False)
        self.config = load_config()
        # A new Saver session must establish the destination through Save As,
        # because saved window titles may refer to a different open project.
        self.force_save_as = True
        self.volumes: list[tuple[Path, dict]] = mounted_volumes()
        self.volume_choices: list[tuple[Path, dict] | None] = []
        # Use a new setting key so an old Stop action cannot make the default off.
        self.auto_save_enabled = tk.BooleanVar(value=self.config.get("auto_save_enabled", True))
        self.results: queue.Queue = queue.Queue()
        self.job_running = False
        self.saving = False
        self.pending_immediate_save = False
        self.save_cancel_event: threading.Event | None = None
        self.removal_cancel_pending = False
        self.status_toast: tk.Toplevel | None = None
        self.retry_job_id: str | None = None
        self.job_timer_id: str | None = None
        self.countdown_deadline: float | None = None
        self.main_volume_uuid = self.config.get("volume_uuid")
        self.main_volume_name = self.config.get("volume_name", "")
        self.main_mountpoint = self.config.get("volume_mountpoint", "")
        self.previous_volume_uuids = {
            info.get("VolumeUUID") or str(path) for path, info in self.volumes
        }

        current_main = next(
            (item for item in self.volumes
             if (item[1].get("VolumeUUID") or str(item[0])) == self.main_volume_uuid),
            None,
        )
        if current_main:
            self._remember_volume(*current_main)
        elif self.volumes:
            # If the remembered stick is away at launch, use an attached stick as main.
            self._remember_volume(*self.volumes[0])

        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="xTool Studio direkt auf USB speichern",
            font=("TkDefaultFont", 15, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text="Speichert das aktuelle xTool Studio Projekt auf den ausgewählten Stick. Alle Arbeitsflächen des Projekts werden gemeinsam gespeichert.",
            wraplength=560,
        ).pack(anchor="w", pady=(6, 14))

        ttk.Label(frame, text="USB-Stick").pack(anchor="w", pady=(0, 5))
        volume_row = ttk.Frame(frame)
        volume_row.pack(fill="x")
        self.volume_box = ttk.Combobox(volume_row, state="readonly")
        self.volume_box.pack(side="left", fill="x", expand=True)
        self.volume_box.bind("<<ComboboxSelected>>", self.on_volume_choice)
        ttk.Button(volume_row, text="Laufwerke aktualisieren", command=self.refresh_volumes).pack(side="left", padx=(8, 0))

        ttk.Label(frame, text="Projektname auf diesem Mac").pack(anchor="w", pady=(14, 5))
        self.name_var = tk.StringVar(value=self.config.get("default_name", "xTool-Projekt"))
        ttk.Entry(frame, textvariable=self.name_var).pack(fill="x")
        self.name_var.trace_add("write", self.persist_name)

        ttk.Checkbutton(
            frame,
            text="Auto-Speichern",
            variable=self.auto_save_enabled,
            command=self.on_auto_save_toggle,
        ).pack(anchor="w", pady=(12, 0))
        ttk.Label(
            frame,
            text="Auto-Speichern muss an sein. Start beginnt den Countdown; während des Jobs wird ein neu eingesteckter Stick sofort beschrieben.",
            wraplength=560,
        ).pack(anchor="w", pady=(3, 0))

        self.status_slot = ttk.Frame(frame, height=42)
        self.status_slot.pack(fill="x", pady=(18, 0))
        self.status_slot.pack_propagate(False)
        self.status = ttk.Label(self.status_slot, text="", wraplength=560)
        self.status.pack(fill="both", anchor="w")

        self.progress = ttk.Progressbar(frame, mode="determinate", maximum=10, value=0)
        self.progress.pack(fill="x", pady=(7, 0))

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(20, 0))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop_job, state="disabled")
        self.stop_button.pack(side="left")
        ttk.Button(buttons, text="Update", command=self.open_update_page).pack(side="left", padx=(8, 0))
        self.start_button = ttk.Button(buttons, text="Start", command=self.start_job)
        self.start_button.pack(side="right")

        self._render_volume_choices()
        self._show_stopped_status()
        self.root.after(1500, self.poll_volumes)
        self.root.after(150, self.collect_worker_results)

    def open_update_page(self) -> None:
        webbrowser.open(UPDATE_URL)

    def persist_name(self, *_args) -> None:
        self.config["default_name"] = self.name_var.get()
        save_config(self.config)

    def _remember_volume(self, path: Path, info: dict) -> None:
        volume_uuid = info.get("VolumeUUID") or str(path)
        name = info.get("VolumeName") or path.name
        mountpoint = str(path)
        changed = (
            volume_uuid != self.main_volume_uuid
            or name != self.main_volume_name
            or mountpoint != self.main_mountpoint
        )
        self.main_volume_uuid = volume_uuid
        self.main_volume_name = name
        self.main_mountpoint = mountpoint
        self.config["volume_uuid"] = volume_uuid
        self.config["volume_name"] = name
        self.config["volume_mountpoint"] = mountpoint
        if changed:
            save_config(self.config)

    def _render_volume_choices(self) -> None:
        main_index = next(
            (i for i, (path, info) in enumerate(self.volumes)
             if (info.get("VolumeUUID") or str(path)) == self.main_volume_uuid),
            None,
        )
        if main_index is None:
            name = self.main_volume_name or "USB-Stick"
            mountpoint = self.main_mountpoint or "/Volumes"
            choices: list[tuple[Path, dict] | None] = [None, *self.volumes]
            labels = [f"{name} — {mountpoint} (wartet)"]
            labels.extend(f"{info.get('VolumeName') or path.name} — {path}" for path, info in self.volumes)
            self.volume_choices = choices
            self.volume_box.configure(values=labels)
            self.volume_box.current(0)
        else:
            self.volume_choices = list(self.volumes)
            labels = [f"{info.get('VolumeName') or path.name} — {path}" for path, info in self.volumes]
            self.volume_box.configure(values=labels)
            self.volume_box.current(main_index)

    def _current_main_volume(self) -> tuple[Path, dict] | None:
        return next(
            (item for item in self.volumes
             if (item[1].get("VolumeUUID") or str(item[0])) == self.main_volume_uuid),
            None,
        )

    def on_volume_choice(self, _event=None) -> None:
        index = self.volume_box.current()
        if not (0 <= index < len(self.volume_choices)):
            return
        choice = self.volume_choices[index]
        if choice is None:
            return
        new_uuid = choice[1].get("VolumeUUID") or str(choice[0])
        if new_uuid == self.main_volume_uuid:
            return
        self._remember_volume(*choice)
        self._render_volume_choices()
        self._handle_new_main_volume(immediate=self.job_running)

    def on_auto_save_toggle(self) -> None:
        self.config["auto_save_enabled"] = self.auto_save_enabled.get()
        save_config(self.config)
        if not self.auto_save_enabled.get():
            self.pending_immediate_save = False
        if not self.job_running or self.saving:
            return
        if not self.auto_save_enabled.get():
            self._cancel_countdown()
            self._update_job_status("Auto-Speichern aus · wartet")
        elif self._current_main_volume() is not None:
            self._save_immediately_or_queue()
        else:
            self._cancel_countdown()
            self._update_job_status("wartet auf USB-Stick · kein Countdown")

    def start_job(self) -> None:
        if self.job_running:
            return
        self.job_running = True
        self.pending_immediate_save = False
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        if self._current_main_volume() is None:
            self._cancel_countdown()
            self._update_job_status("wartet auf USB-Stick · kein Countdown")
        elif self.auto_save_enabled.get():
            self._save_immediately_or_queue()
        else:
            self._cancel_countdown()
            self._update_job_status("Auto-Speichern aus · Job wartet")

    def stop_job(self) -> None:
        self.job_running = False
        self.pending_immediate_save = False
        self._cancel_countdown()
        if self.retry_job_id is not None:
            self.root.after_cancel(self.retry_job_id)
            self.retry_job_id = None
        if self.saving and self.save_cancel_event is not None:
            self.save_cancel_event.set()
            threading.Thread(target=dismiss_after_cancel, daemon=True).start()
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        if self.saving:
            self._show_stopped_status("laufender Speicherschritt wird noch abgeschlossen")
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        else:
            self._show_stopped_status()

    def _show_stopped_status(self, detail: str = "") -> None:
        auto_state = "an" if self.auto_save_enabled.get() else "aus"
        message = f"Gestoppt · Auto-Speichern {auto_state} · Start drücken"
        if detail:
            message = f"Gestoppt · {detail}"
        waiting = self.main_volume_name or "USB-Stick"
        if self._current_main_volume() is None and self.main_volume_uuid:
            message += f" · {waiting} wartet"
        self.status.configure(text=f"● {message}")
        if not self.saving:
            self.progress.stop()
            self.progress.configure(mode="determinate", maximum=10, value=0)

    def _update_job_status(self, detail: str = "") -> None:
        if not self.job_running:
            self._show_stopped_status(detail)
            return
        if self.removal_cancel_pending:
            name = self.main_volume_name or "USB-Stick"
            self.status.configure(text=f"● Job pausiert · {name} wartet auf erneutes Einstecken")
            return
        if self.saving:
            self.status.configure(text="● Job läuft · Projekt wird gespeichert …")
            return
        if self._current_main_volume() is None:
            name = self.main_volume_name or "USB-Stick"
            self.status.configure(text=f"● Job läuft · {name} wartet · kein Countdown")
            self.progress.stop()
            self.progress.configure(mode="determinate", maximum=10, value=0)
            return
        if not self.auto_save_enabled.get():
            self.status.configure(text="● Job läuft · Auto-Speichern aus · wartet")
            self.progress.stop()
            self.progress.configure(mode="determinate", maximum=10, value=0)
            return
        remaining = 0 if self.countdown_deadline is None else max(0, int(self.countdown_deadline - time.monotonic() + 0.999))
        text = f"Job läuft · nächster Speichervorgang in {remaining} s"
        if detail:
            text += f" · {detail}"
        self.status.configure(text=f"● {text}")
        self.progress.stop()
        self.progress.configure(mode="determinate", maximum=10, value=10 - min(10, remaining))

    def _start_countdown(self, seconds: int = 10) -> None:
        self._cancel_countdown()
        if not self.job_running or not self.auto_save_enabled.get() or self._current_main_volume() is None:
            self._update_job_status()
            return
        self.countdown_deadline = time.monotonic() + seconds
        self._update_job_status()
        self.job_timer_id = self.root.after(250, self._countdown_tick)

    def _cancel_countdown(self) -> None:
        if self.job_timer_id is not None:
            try:
                self.root.after_cancel(self.job_timer_id)
            except tk.TclError:
                pass
        self.job_timer_id = None
        self.countdown_deadline = None
        self.progress.stop()
        self.progress.configure(mode="determinate", maximum=10, value=0)

    def show_running(self, text: str) -> None:
        """Show the active save operation in the main window without resizing it."""
        self.status.configure(text=f"● {text}")
        self.progress.stop()
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)

    def show_toast(self, text: str) -> None:
        if self.status_toast is not None:
            try:
                self.status_toast.destroy()
            except tk.TclError:
                pass
        toast = tk.Toplevel(self.root)
        toast.title(APP_TITLE)
        toast.resizable(False, False)
        toast.attributes("-topmost", True)
        toast.geometry("390x78")
        ttk.Label(toast, text=text, padding=16, wraplength=350).pack(fill="both", expand=True)
        self.status_toast = toast
        toast.after(3000, lambda: self._close_toast(toast))

    def _close_toast(self, toast: tk.Toplevel) -> None:
        try:
            if toast.winfo_exists():
                toast.destroy()
        except tk.TclError:
            pass
        if self.status_toast is toast:
            self.status_toast = None

    def _pause_for_removed_stick(self) -> None:
        if not self.job_running:
            return
        self._cancel_countdown()
        if self.saving:
            self.removal_cancel_pending = True
            if self.save_cancel_event is not None:
                self.save_cancel_event.set()
            threading.Thread(target=dismiss_after_cancel, daemon=True).start()
        self.status.configure(text="● Stick ausgeworfen · Job pausiert, wartet auf Stick")
        self.show_toast("USB-Stick ausgeworfen · Job pausiert")

    def _countdown_tick(self) -> None:
        self.job_timer_id = None
        if not self.job_running or self.saving:
            return
        if self._current_main_volume() is None:
            self._cancel_countdown()
            self._update_job_status()
            return
        if not self.auto_save_enabled.get():
            self._cancel_countdown()
            self._update_job_status()
            return
        if self.countdown_deadline is None:
            self._start_countdown()
            return
        if self.countdown_deadline <= time.monotonic():
            self.countdown_deadline = None
            self._begin_save()
            return
        self._update_job_status()
        self.job_timer_id = self.root.after(250, self._countdown_tick)

    def _handle_new_main_volume(self, immediate: bool) -> None:
        self._render_volume_choices()
        if not self.job_running:
            self._show_stopped_status()
        elif immediate and self.auto_save_enabled.get():
            # A newly connected destination gets its first copy without a countdown.
            self._save_immediately_or_queue()
        elif self.auto_save_enabled.get():
            self._start_countdown()
        else:
            self._cancel_countdown()
            self._update_job_status("Auto-Speichern ist aus")

    def _begin_save(self) -> None:
        if not self.job_running or self.saving or not self.auto_save_enabled.get():
            return
        main_volume = self._current_main_volume()
        if main_volume is None:
            self._update_job_status()
            return
        volume, info = main_volume
        if not volume.is_dir():
            self._update_job_status()
            return

        volume_uuid = info.get("VolumeUUID") or str(volume)
        previous = self.config.get("saved_projects", {}).get(volume_uuid, {})
        filename = previous.get("filename")
        expected_title = previous.get("window_title")
        saved_mountpoint = previous.get("mountpoint")
        prior_file = volume / filename if filename else None
        if prior_file is not None and prior_file.is_file() and saved_mountpoint in (None, str(volume)):
            destination = prior_file
        else:
            destination = unused_project_path(volume, self.name_var.get())
            expected_title = None
        if self.force_save_as:
            expected_title = None

        self._cancel_countdown()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.show_running("Job läuft · Projekt wird gespeichert …")
        self.saving = True
        self.save_cancel_event = threading.Event()
        self.removal_cancel_pending = False
        try:
            threading.Thread(
                target=self._save_worker,
                args=(volume, destination, expected_title, volume_uuid, self.save_cancel_event),
                daemon=True,
            ).start()
        except RuntimeError as error:
            self.saving = False
            self.job_running = False
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self._show_stopped_status("Speicherjob konnte nicht gestartet werden")
            messagebox.showerror(APP_TITLE, f"Speicherjob konnte nicht gestartet werden:\n{error}")

    def _save_immediately_or_queue(self) -> None:
        if self.saving:
            self.pending_immediate_save = True
            self._update_job_status("neuer Stick erkannt; speichert sofort danach")
        else:
            self._begin_save()

    def _save_worker(
        self,
        volume: Path,
        destination: Path,
        expected_title: str | None,
        volume_uuid: str,
        cancel_event: threading.Event,
    ) -> None:
        try:
            if not volume.is_dir():
                raise SaveCancelled
            already_exists = destination.is_file()
            window_title = save_open_studio_project(destination.parent, destination.name, expected_title, cancel_event)
            if cancel_event.is_set():
                raise SaveCancelled
            if not volume.is_dir():
                raise SaveCancelled
            current_info = volume_info(volume)
            current_uuid = current_info.get("VolumeUUID")
            if current_uuid and current_uuid != volume_uuid:
                raise OSError("An diesem Speicherort steckt inzwischen ein anderer Stick.")
            if already_exists:
                self.results.put(("save_ok", volume_uuid, destination.name, window_title, str(volume)))
                return
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if cancel_event.is_set():
                    raise SaveCancelled
                if not volume.is_dir():
                    raise SaveCancelled
                if destination.is_file():
                    self.results.put(("save_ok", volume_uuid, destination.name, window_title, str(volume)))
                    return
                time.sleep(0.2)
            raise OSError(
                f"Die Datei „{destination.name}“ ist nicht am gewählten Stick aufgetaucht. "
                "Prüfe den Speicherort im Finder-Dialog."
            )
        except SaveCancelled:
            self.results.put(("drive_lost",))
        except StudioInactive:
            self.results.put(("studio_inactive",))
        except subprocess.CalledProcessError as error:
            details = error.stderr.strip() or error.stdout.strip() or str(error)
            if "not allowed" in details.lower() or "assistive" in details.lower() or "accessibility" in details.lower():
                details = (
                    "macOS benötigt Bedienungshilfen-Zugriff für die App, mit der du Python startest. "
                    "Aktiviere ihn unter Systemeinstellungen → Datenschutz & Sicherheit → Bedienungshilfen."
                )
            if cancel_event.is_set() or not volume.is_dir():
                self.results.put(("drive_lost",))
            else:
                self.results.put(("save_error", details))
        except (OSError, subprocess.SubprocessError) as error:
            if cancel_event.is_set() or not volume.is_dir():
                self.results.put(("drive_lost",))
            else:
                self.results.put(("save_error", str(error)))

    def collect_worker_results(self) -> None:
        try:
            while True:
                result = self.results.get_nowait()
                kind = result[0]
                if kind == "save_ok":
                    _, volume_uuid, filename, window_title, mountpoint = result
                    self.force_save_as = False
                    self.config.setdefault("saved_projects", {})[volume_uuid] = {
                        "filename": filename,
                        "window_title": window_title,
                        "mountpoint": mountpoint,
                    }
                    save_config(self.config)
                    self.saving = False
                    self.save_cancel_event = None
                    if self.job_running:
                        if self.pending_immediate_save and self.auto_save_enabled.get():
                            self.pending_immediate_save = False
                            self._begin_save()
                        else:
                            self._start_countdown()
                    else:
                        self._show_stopped_status(f"gespeichert: {filename}")
                elif kind == "drive_lost":
                    self.saving = False
                    self.save_cancel_event = None
                    self.removal_cancel_pending = False
                    if self.job_running and self.pending_immediate_save and self.auto_save_enabled.get() and self._current_main_volume() is not None:
                        self.pending_immediate_save = False
                        self._begin_save()
                    elif self.job_running:
                        self.pending_immediate_save = False
                        self._update_job_status("Stick fehlt · Job pausiert")
                    else:
                        self.pending_immediate_save = False
                        self._show_stopped_status("Speicherschritt abgebrochen")
                elif kind == "studio_inactive":
                    self.saving = False
                    self.save_cancel_event = None
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=10, value=0)
                    if self.job_running and self.auto_save_enabled.get():
                        self.status.configure(text="● Job läuft · wartet auf xTool Studio, ohne den Fokus zu ändern")
                        self.retry_job_id = self.root.after(1000, self.retry_save)
                    else:
                        self._show_stopped_status("xTool Studio ist nicht aktiv")
                elif kind == "save_error":
                    _, error = result
                    self.saving = False
                    self.save_cancel_event = None
                    if self.job_running and self.pending_immediate_save and self.auto_save_enabled.get() and self._current_main_volume() is not None:
                        self.pending_immediate_save = False
                        self._begin_save()
                    else:
                        self.pending_immediate_save = False
                        self.job_running = False
                        self._cancel_countdown()
                        self.start_button.configure(state="normal")
                        self.stop_button.configure(state="disabled")
                        self._show_stopped_status("Speichern fehlgeschlagen")
                        messagebox.showerror(APP_TITLE, f"Speichern fehlgeschlagen:\n{error}")
        except queue.Empty:
            pass
        self.root.after(150, self.collect_worker_results)

    def retry_save(self) -> None:
        self.retry_job_id = None
        if not self.job_running or not self.auto_save_enabled.get():
            return
        if self._current_main_volume() is None:
            self._update_job_status("wartet auf USB-Stick · kein Countdown")
        else:
            self._save_immediately_or_queue()

    def refresh_volumes(self) -> None:
        self.poll_volumes(reschedule=False)

    def poll_volumes(self, reschedule: bool = True) -> None:
        old_uuids = set(self.previous_volume_uuids)
        current_volumes = mounted_volumes()
        current_uuids = {info.get("VolumeUUID") or str(path) for path, info in current_volumes}
        new_items = [
            item for item in current_volumes
            if (item[1].get("VolumeUUID") or str(item[0])) not in old_uuids
        ]
        main_uuid = self.main_volume_uuid
        main_was_present = main_uuid in old_uuids if main_uuid else False
        current_main = next(
            (item for item in current_volumes
             if (item[1].get("VolumeUUID") or str(item[0])) == main_uuid),
            None,
        )
        self.volumes = current_volumes

        if main_was_present and not current_main and self.job_running:
            self._pause_for_removed_stick()

        if current_main:
            self._remember_volume(*current_main)
            reinserted_main = any(
                (info.get("VolumeUUID") or str(path)) == main_uuid
                for path, info in new_items
            )
            if reinserted_main and self.job_running and self.auto_save_enabled.get():
                self._save_immediately_or_queue()
        elif current_volumes:
            replacement = new_items[0] if new_items else current_volumes[0]
            immediate = self.job_running and (main_was_present or bool(new_items) or not main_uuid)
            self._remember_volume(*replacement)
            self._handle_new_main_volume(immediate=immediate)
        else:
            self._render_volume_choices()
            if self.job_running:
                self._cancel_countdown()
                self._update_job_status()
            else:
                self._show_stopped_status("USB-Stick wartet")

        self.previous_volume_uuids = current_uuids
        self._render_volume_choices()
        if reschedule:
            self.root.after(1500, self.poll_volumes)

def main() -> None:
    root = tk.Tk()
    XToolUSBSaver(root)
    root.mainloop()


if __name__ == "__main__":
    main()
