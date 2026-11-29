"""Settings page, built from settings_schema.py."""

from __future__ import annotations

import asyncio
import tkinter as tk
from tkinter import messagebox, ttk

from ..cameras import list_cameras
from ..config import Config, load_config, save_config, validate
from ..paths import CONFIG_FILE
from ..settings_schema import BY_KEY, PRESETS, SETTINGS, Setting
from .common import AMBER, Page, ScrollFrame, wrapped

_AUTOMATIC = "(automatic)"
_TITLE = "Presence Watchdog"


def to_text(setting: Setting, value) -> str:
    if setting.camera_choice:
        return value or _AUTOMATIC
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def from_text(setting: Setting, text: str, current):
    """Turn what is in a widget into the setting's type. Raises ValueError."""
    if isinstance(current, str):
        return "" if text == _AUTOMATIC else text.strip()
    try:
        number = float(text.strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{setting.label}: '{text}' is not a number") from None
    if isinstance(current, int):
        if not number.is_integer():
            raise ValueError(f"{setting.label}: must be a whole number")
        return int(number)
    return number


class SettingsPage(Page):
    title = "Settings"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Quick presets:").pack(side="left")
        for name in PRESETS:
            ttk.Button(top, text=name, command=lambda n=name: self._preset(n)).pack(
                side="left", padx=(app.px(6), 0)
            )
        self._advanced = tk.BooleanVar(master=self, value=False)
        ttk.Checkbutton(
            top, text="Show advanced settings", variable=self._advanced, command=self._layout
        ).pack(side="right")

        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", pady=(app.px(10), 0))
        self._save_button = ttk.Button(footer, text="Save", command=self.save)
        self._save_button.pack(side="left", ipadx=app.px(10))
        ttk.Button(footer, text="Undo unsaved changes", command=self.reload).pack(side="left", padx=app.px(8))
        ttk.Button(footer, text="Restore defaults", command=self._defaults).pack(side="left")
        self._note = ttk.Label(footer, text="")
        self._note.pack(side="left", padx=app.px(12))

        self.scroller = ScrollFrame(self)
        self.scroller.pack(fill="both", expand=True, pady=(app.px(8), 0))
        body = self.scroller.body
        body.columnconfigure(2, weight=1)

        self._variables: dict[tuple[str, str], tk.Variable] = {}
        self._rows: list[tuple[Setting | None, str, list]] = []
        self._camera_boxes: dict[str, ttk.Combobox] = {}
        self._saved = Config()
        self._loading = False
        self._cameras_listed = False

        group = ""
        defaults = Config()
        for setting in SETTINGS:
            if setting.group != group:
                group = setting.group
                head = ttk.Label(body, text=group, style="Head.TLabel")
                self._rows.append((None, group, [(head, {"column": 0, "columnspan": 3, "sticky": "w"})]))
            key = (setting.section, setting.key)
            value = defaults.get(*key)
            label = ttk.Label(body, text=setting.label)
            if isinstance(value, bool):
                variable = tk.BooleanVar(master=self)
                widget = ttk.Checkbutton(body, variable=variable)
            elif setting.camera_choice:
                variable = tk.StringVar(master=self)
                widget = ttk.Combobox(body, textvariable=variable, width=18, state="readonly")
                self._camera_boxes[setting.camera_choice] = widget
            else:
                variable = tk.StringVar(master=self)
                holder = ttk.Frame(body)
                if setting.low is not None:
                    box = ttk.Spinbox(
                        holder, textvariable=variable, from_=setting.low, to=setting.high,
                        increment=setting.step, width=8,
                    )
                    # The spinbox would overwrite the text when it is created.
                else:
                    box = ttk.Entry(holder, textvariable=variable, width=18)
                box.pack(side="left")
                ttk.Label(holder, text=setting.unit, style="Muted.TLabel").pack(side="left", padx=app.px(4))
                widget = holder
            variable.trace_add("write", lambda *_: self._mark())
            self._variables[key] = variable
            limits = f"  ({setting.low:g} to {setting.high:g})" if setting.low is not None else ""
            note = wrapped(body, (setting.help + limits).strip(), "Muted.TLabel")
            self._rows.append(
                (
                    setting, group,
                    [
                        (label, {"column": 0, "sticky": "nw", "padx": (app.px(12), app.px(10))}),
                        (widget, {"column": 1, "sticky": "nw", "padx": (0, app.px(12))}),
                        (note, {"column": 2, "sticky": "new"}),
                    ],
                )
            )
        self._layout()
        self.reload()

    def _layout(self) -> None:
        advanced = self._advanced.get()
        for _, _, cells in self._rows:
            for widget, _options in cells:
                widget.grid_forget()
        visible_groups = {s.group for s, _, _ in self._rows if s and (advanced or not s.advanced)}
        line = 0
        for setting, group, cells in self._rows:
            if group not in visible_groups or (setting and setting.advanced and not advanced):
                continue
            pad = (self.app.px(14), self.app.px(4)) if setting is None else self.app.px(3)
            for widget, options in cells:
                widget.grid(row=line, pady=pad, **options)
            line += 1

    # --- values ------------------------------------------------------------

    def _show_values(self, config: Config) -> None:
        self._loading = True
        try:
            for setting in SETTINGS:
                key = (setting.section, setting.key)
                value = config.get(*key)
                self._variables[key].set(value if isinstance(value, bool) else to_text(setting, value))
        finally:
            self._loading = False
        self._mark()

    def collect(self) -> Config:
        """The settings as shown. Raises ValueError with a readable message."""
        config = Config()
        for setting in SETTINGS:
            key = (setting.section, setting.key)
            variable = self._variables[key]
            if isinstance(config.get(*key), bool):
                config.set(*key, bool(variable.get()))
            else:
                config.set(*key, from_text(setting, variable.get(), config.get(*key)))
        validate(config)
        return config

    def has_changes(self) -> bool:
        try:
            return self.collect() != self._saved
        except ValueError:
            return True

    def _mark(self) -> None:
        if self._loading:
            return
        changed = self.has_changes()
        self._save_button.state(["!disabled"] if changed else ["disabled"])
        self._note.configure(text="Unsaved changes" if changed else "", foreground=AMBER)

    def reload(self) -> None:
        try:
            self._saved = load_config(CONFIG_FILE)
        except Exception as error:
            self._saved = Config()
            self._show_values(self._saved)
            self._save_button.state(["!disabled"])
            self._note.configure(
                text=f"config.toml is invalid ({error}). Defaults are shown; Save replaces the file.",
                foreground=AMBER,
            )
            return
        self._show_values(self._saved)

    def save(self) -> bool:
        try:
            config = self.collect()
            # Judged by the saved settings, so switching the check off needs it.
            if not self.app.authorize("change the watchdog's settings"):
                return False
            save_config(config, CONFIG_FILE)
        except (ValueError, OSError) as error:
            messagebox.showerror(_TITLE, f"Not saved.\n\n{error}", parent=self.app)
            return False
        self._saved = config
        self._show_values(config)
        self._note.configure(text="Saved. A running watchdog applies it by itself.", foreground="#1e7d32")
        return True

    def _preset(self, name: str) -> None:
        for key, value in PRESETS[name].items():
            self._variables[key].set(to_text(BY_KEY[key], value))

    def _defaults(self) -> None:
        if messagebox.askyesno(
            _TITLE, "Show all default values? Nothing is saved until you press Save.", parent=self.app
        ):
            self._show_values(Config())

    # --- page ----------------------------------------------------------------

    def on_show(self) -> None:
        if not self.has_changes():
            self.reload()  # the file may have been edited by hand
        if not self._cameras_listed:
            self._cameras_listed = True
            self.app.background(lambda: asyncio.run(list_cameras()), done=self._fill_cameras,
                                failed=lambda _error: None)

    def _fill_cameras(self, found: dict) -> None:
        for kind, box in self._camera_boxes.items():
            box.configure(values=[_AUTOMATIC, *found.get(kind, [])])

    def can_leave(self) -> bool:
        if not self.has_changes():
            return True
        answer = messagebox.askyesnocancel(_TITLE, "Save your changes to the settings?", parent=self.app)
        if answer is None:
            return False
        if answer:
            return self.save()
        self.reload()
        return True
