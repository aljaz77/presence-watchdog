"""Settings saving, training sessions, reload, status, startup, permission checks.

Nothing here touches the real profile, settings, Startup folder or registry.
"""

import io
import tempfile
import unittest
from unittest import mock
import winreg
from dataclasses import fields
from pathlib import Path

import numpy as np
import win32crypt

from presence_watchdog import diagnostics, startup
from presence_watchdog.config import Config, load_config, save_config, validate
from presence_watchdog.control import StatusWriter, read_status
from presence_watchdog.gui.home import describe_state
from presence_watchdog.gui.logpage import read_tail
from presence_watchdog.gui.settings import from_text, to_text
from presence_watchdog.paths import CONFIG_FILE
from presence_watchdog.profile import (
    add_session,
    delete_profile,
    load_profile,
    new_profile,
    remove_session,
    restore_backup,
    save_profile,
)
from presence_watchdog.reload import Watched
from presence_watchdog.settings_schema import BY_KEY, PRESETS, SETTINGS
from presence_watchdog.trainer import consistency, drop_thin_cameras, resemblance


def unit(vector):
    return (vector / np.linalg.norm(vector)).astype(np.float32)


def person(seed, count, noise=0.03):
    """`count` samples of one made-up person: small variations of one vector."""
    rng = np.random.default_rng(seed)
    centre = unit(rng.normal(size=128))
    return [unit(centre + rng.normal(size=128) * noise) for _ in range(count)]


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class SchemaTests(unittest.TestCase):
    def test_every_setting_is_described_exactly_once(self):
        config = Config()
        in_config = {
            (section.name, item.name)
            for section in fields(config)
            for item in fields(getattr(config, section.name))
        }
        self.assertEqual(set(BY_KEY), in_config)
        self.assertEqual(len(SETTINGS), len(BY_KEY))

    def test_defaults_are_valid(self):
        validate(Config())

    def test_presets_are_valid_and_strict_is_the_default(self):
        for name, values in PRESETS.items():
            config = Config()
            for key, value in values.items():
                config.set(*key, value)
            validate(config)
            if name == "Strict":  # since 0.4.0 (D27)
                self.assertEqual(config, Config())

    def test_every_value_survives_the_widgets(self):
        config = Config()
        for setting in SETTINGS:
            value = config.get(setting.section, setting.key)
            if not isinstance(value, bool):
                self.assertEqual(from_text(setting, to_text(setting, value), value), value, setting.key)

    def test_widget_text_errors_and_decimal_comma(self):
        interval = BY_KEY[("timing", "check_interval_s")]
        self.assertEqual(from_text(interval, "2,5", 5.0), 2.5)
        with self.assertRaises(ValueError):
            from_text(interval, "soon", 5.0)
        with self.assertRaises(ValueError):
            from_text(BY_KEY[("lock", "checks_nobody")], "2.5", 3)


class SaveConfigTests(Folder):
    def test_round_trip_with_awkward_text_and_backup(self):
        path = self.folder / "config.toml"
        config = Config()
        config.color.name_contains = 'HP "HD" \\ camera é\n# not a comment'
        config.lock.lock_when_others_present = True
        config.timing.check_interval_s = 7.5
        save_config(config, path)
        self.assertEqual(load_config(path), config)
        save_config(Config(), path)
        self.assertEqual(load_config(path.with_name("config.toml.bak")), config)

    def test_invalid_settings_are_not_written(self):
        path = self.folder / "config.toml"
        save_config(Config(), path)
        before = path.read_bytes()
        for section, key, value in (
            ("timing", "check_interval_s", 0.0),
            ("lock", "checks_stranger", 0),
            ("color", "owner_threshold", 0.05),
            ("color", "max_head_turn", float("nan")),
        ):
            config = Config()
            config.set(section, key, value)
            with self.assertRaises(ValueError, msg=key):
                save_config(config, path)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_both_cameras_off_is_rejected(self):
        config = Config()
        config.color.enabled = config.infrared.enabled = False
        with self.assertRaises(ValueError):
            validate(config)

    def test_a_version_0_1_config_still_loads(self):
        path = self.folder / "config.toml"
        path.write_text("[timing]\ncheck_interval_s = 5.0\n[lock]\nchecks_nobody = 3\n", encoding="utf-8")
        expected = Config()
        expected.timing.check_interval_s = 5.0
        expected.lock.checks_nobody = 3
        self.assertEqual(load_config(path), expected)

    def test_whole_number_setting_rejects_decimals(self):
        path = self.folder / "config.toml"
        path.write_text("[lock]\nchecks_nobody = 2.9\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_config(path)


class ProfileSessionTests(Folder):
    def test_profile_written_by_version_0_1_loads(self):
        color, infrared = person(1, 6), person(2, 4)
        buffer = io.BytesIO()
        # Exactly what 0.1.0 stored.
        np.savez(buffer, color=np.stack(color), infrared=np.stack(infrared),
                 created=np.array("2026-11-27T19:00:00"))
        path = self.folder / "owner.bin"
        path.write_bytes(
            win32crypt.CryptProtectData(buffer.getvalue(), "PresenceWatchdog", None, None, None, 0)
        )
        profile = load_profile(path)
        np.testing.assert_array_equal(profile.color, np.stack(color))
        self.assertEqual([s.label for s in profile.sessions], ["First enrolment"])
        self.assertEqual(profile.count(1, "infrared"), 4)

    def test_add_and_remove_sessions(self):
        base = new_profile(person(1, 6), person(2, 6))
        bigger = add_session(base, person(1, 3), [], "with glasses")
        self.assertEqual((len(base.color), len(bigger.color), len(bigger.infrared)), (6, 9, 6))
        self.assertEqual((bigger.count(2, "color"), bigger.count(2, "infrared")), (3, 0))
        path = self.folder / "owner.bin"
        save_profile(bigger, path)
        loaded = load_profile(path)
        self.assertEqual([s.label for s in loaded.sessions][1], "with glasses")
        back = remove_session(loaded, 2)
        np.testing.assert_array_equal(back.color, base.color)

    def test_session_numbers_are_not_reused(self):
        profile = add_session(add_session(new_profile(person(1, 5), []), person(1, 2), [], "a"),
                              person(1, 2), [], "b")
        profile = add_session(remove_session(profile, 2), person(1, 2), [], "c")
        self.assertEqual([s.id for s in profile.sessions], [1, 3, 4])

    def test_last_session_cannot_be_removed(self):
        with self.assertRaises(ValueError):
            remove_session(new_profile(person(1, 5), []), 1)
        with self.assertRaises(ValueError):
            add_session(new_profile(person(1, 5), []), [], [], "empty")

    def test_backup_restore_toggles_and_delete_removes_everything(self):
        path, backup = self.folder / "p.bin", self.folder / "b.bin"
        save_profile(new_profile(person(1, 5), []), path, backup)
        self.assertFalse(backup.exists())
        save_profile(new_profile(person(2, 7), []), path, backup)
        restore_backup(path, backup)
        self.assertEqual(len(load_profile(path).color), 5)
        restore_backup(path, backup)
        self.assertEqual(len(load_profile(path).color), 7)
        delete_profile(path, backup)
        self.assertEqual(list(self.folder.iterdir()), [])


class TrainingGuardTests(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.profile = new_profile(person(1, 20), person(2, 20))

    def test_same_person_is_accepted(self):
        result = resemblance({"color": person(1, 8), "infrared": person(2, 8)}, self.profile, self.config)
        self.assertTrue(result.matches)

    def test_another_person_is_flagged(self):
        result = resemblance({"color": person(7, 8), "infrared": person(8, 8)}, self.profile, self.config)
        self.assertFalse(result.matches)

    def test_one_camera_clearly_different_is_flagged(self):
        result = resemblance({"color": person(1, 8), "infrared": person(8, 8)}, self.profile, self.config)
        self.assertFalse(result.matches)

    def test_nothing_to_compare_is_flagged(self):
        profile = new_profile(person(1, 20), [])
        result = resemblance({"color": [], "infrared": person(2, 8)}, profile, self.config)
        self.assertFalse(result.matches)

    def test_thin_cameras_are_dropped(self):
        samples = {"color": person(1, 20), "infrared": person(2, 3)}
        self.assertEqual(drop_thin_cameras(samples, 15), ["infrared"])
        self.assertEqual((len(samples["color"]), len(samples["infrared"])), (20, 0))

    def test_consistency_needs_samples(self):
        self.assertIsNone(consistency(person(1, 3)))
        self.assertGreater(consistency(person(1, 10))[0], 0.8)


class ReloadTests(Folder):
    def test_changes_errors_and_recovery(self):
        path = self.folder / "config.toml"
        save_config(Config(), path)
        watched = Watched(path, load_config)
        self.assertEqual(watched.poll(), (False, ""))
        changed = Config()
        changed.lock.checks_nobody = 9
        save_config(changed, path)
        self.assertEqual(watched.poll(), (True, ""))
        self.assertEqual(watched.value.lock.checks_nobody, 9)
        path.write_text("[lock]\nchecks_nobdy = 1\n", encoding="utf-8")
        ok, error = watched.poll()
        self.assertFalse(ok)
        self.assertIn("checks_nobdy", error)
        self.assertEqual(watched.value.lock.checks_nobody, 9)  # old settings kept
        self.assertEqual(watched.poll(), (False, ""))  # reported once

    def test_deleted_face_data_is_forgotten(self):
        path = self.folder / "p.bin"
        save_profile(new_profile(person(1, 5), []), path)
        watched = Watched(path, load_profile, forget_when_deleted=True)
        path.unlink()
        self.assertEqual(watched.poll(), (True, ""))
        self.assertIsNone(watched.value)
        save_profile(new_profile(person(1, 6), []), path)
        self.assertEqual(watched.poll(), (True, ""))
        self.assertEqual(len(watched.value.color), 6)


class StatusTests(Folder):
    def test_write_and_read(self):
        path = self.folder / "status.json"
        writer = StatusWriter(path, mode="test")
        writer.update(status="Watching (test mode)")
        self.assertEqual(read_status(path)["status"], "Watching (test mode)")
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_missing_or_broken_file(self):
        self.assertIsNone(read_status(self.folder / "none.json"))
        (self.folder / "bad.json").write_text("{", encoding="utf-8")
        self.assertIsNone(read_status(self.folder / "bad.json"))

    def headline(self, running=True, **status):
        return describe_state(running, {"mode": "protect", **status}, 1000.0)[0]

    def test_headlines_never_overclaim(self):
        self.assertEqual(self.headline(running=False, status="Watching"), "Not protecting")
        self.assertEqual(self.headline(status="Watching"), "Protecting")
        self.assertEqual(self.headline(status="NOT PROTECTING: camera unavailable"), "Not protecting")
        self.assertEqual(self.headline(status="Watching", paused_until=1600), "Paused")
        self.assertEqual(self.headline(status="Watching (test mode)", mode="test"), "Test mode")
        self.assertEqual(self.headline(status="Remote desktop session; not checking"), "On hold")
        self.assertEqual(describe_state(True, None, 0)[0], "Starting")
        # Rule 10: do not promise to lock an empty chair when that is off.
        status = {"mode": "protect", "status": "Watching, an empty chair does not lock"}
        self.assertNotIn("when you are not there", describe_state(True, status, 1000.0)[1])

    def test_one_camera_failing_is_shown(self):
        status = {"mode": "protect", "status": "Watching with one camera: infrared camera not working"}
        headline, text, colour = describe_state(True, status, 1000.0)
        self.assertEqual(headline, "Protecting")
        self.assertIn("Infrared camera not working", text)
        self.assertNotEqual(colour, describe_state(True, {"mode": "protect", "status": "Watching"}, 1000.0)[2])

    def test_log_tail_filter(self):
        path = self.folder / "w.log"
        path.write_text("d INFO owner\nd WARNING Locking Windows\nd INFO Stopped\n", encoding="utf-8")
        self.assertEqual(len(read_tail(path, important_only=True).splitlines()), 2)
        self.assertEqual(read_tail(self.folder / "none.log"), "")


class StartupTests(Folder):
    """Uses a temporary folder in place of the real Startup folder."""

    def test_on_and_off(self):
        self.assertIs(startup.autostart_state(self.folder), startup.Autostart.OFF)
        startup.set_autostart(True, self.folder)
        # Not the real switch in Task Manager, which the owner may have turned off.
        for disabled, state in ((False, startup.Autostart.ON), (True, startup.Autostart.DISABLED_BY_WINDOWS)):
            with mock.patch.object(startup, "_disabled_in_windows", return_value=disabled):
                self.assertIs(startup.autostart_state(self.folder), state)
        startup.set_autostart(False, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_shortcut_to_something_else_is_noticed(self):
        startup._write_shortcut(self.folder / startup.SHORTCUT_NAME, "-m something_else", "x")
        self.assertIs(startup.autostart_state(self.folder), startup.Autostart.OTHER_TARGET)

    def test_app_shortcut(self):
        startup.set_app_shortcut("Desktop", True, self.folder)
        self.assertTrue(startup.has_app_shortcut("Desktop", self.folder))
        startup.set_app_shortcut("Desktop", False, self.folder)
        self.assertFalse(startup.has_app_shortcut("Desktop", self.folder))
        with self.assertRaises(ValueError):
            startup.set_app_shortcut("Startup", True, self.folder)


class PermissionTests(unittest.TestCase):
    def test_camera_allowed(self):
        self.assertEqual(diagnostics.camera_permission(lambda *_: "Allow").state, diagnostics.OK)

    def test_desktop_app_switch_off(self):
        def read(root, key, value):
            return "Deny" if key.endswith("NonPackaged") else "Allow"

        check = diagnostics.camera_permission(read)
        self.assertEqual(check.state, diagnostics.FAIL)
        self.assertIn("desktop apps", check.detail)
        self.assertEqual(check.settings_uri, diagnostics.CAMERA_SETTINGS)

    def test_lock_policy(self):
        blocked = lambda root, key, value: 1 if root == winreg.HKEY_CURRENT_USER else None
        self.assertEqual(diagnostics.lock_permitted(blocked).state, diagnostics.FAIL)
        self.assertEqual(diagnostics.lock_permitted(lambda *_: None).state, diagnostics.OK)

    def test_notifications_off_is_a_warning(self):
        self.assertEqual(diagnostics.notifications(lambda *_: 0).state, diagnostics.WARN)

    def test_models_are_intact(self):
        self.assertEqual(diagnostics.models().state, diagnostics.OK)


if __name__ == "__main__":
    unittest.main()


class FirstStartTests(unittest.TestCase):
    def test_colour_only_offered_only_without_infrared(self):
        from presence_watchdog.gui.app import colour_only_suggested

        self.assertTrue(colour_only_suggested({"color": [(0, "Cam")], "infrared": []}))
        self.assertFalse(colour_only_suggested({"color": [(0, "Cam")], "infrared": [(1, "IR")]}))
        self.assertFalse(colour_only_suggested({"color": [], "infrared": []}))


class LauncherTests(unittest.TestCase):
    def test_source_shortcuts_keep_their_old_arguments(self):
        # Shortcuts made by 0.2.0 and 0.3.0 must still count as "pointing here".
        from presence_watchdog import startup
        from presence_watchdog.control import pythonw

        self.assertEqual(startup._command("run"), (pythonw(), "-m presence_watchdog run"))
        self.assertEqual(startup._command("gui"), (pythonw(), "-m presence_watchdog gui"))

    def test_packaged_build_starts_its_own_exe(self):

        from presence_watchdog import control

        with mock.patch.object(control, "FROZEN", True):
            self.assertEqual(control.launcher(), [str(control.ROOT / "PresenceWatchdog.exe")])
