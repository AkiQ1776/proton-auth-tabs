# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
"""Storage, migration, path checks and removal. Uses only temporary folders."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import pat_core as core  # noqa: E402


def put(path, text="secret"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def snapshot(top):
    out = {}
    for folder, dirs, files in os.walk(top):
        for name in dirs + files:
            p = os.path.join(folder, name)
            if os.path.islink(p):
                out[p] = ("link", os.readlink(p))
            elif os.path.isfile(p):
                with open(p, "rb") as f:
                    out[p] = ("file", f.read())
            else:
                out[p] = ("dir", None)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pat-test-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = os.path.join(self.tmp, "home")
        os.mkdir(self.home)

    def store(self, **env):
        return core.Store(self.home, dict(env, HOME=self.home))

    def path(self, *parts):
        return os.path.join(self.home, *parts)

    def defaults(self):
        for base in (".local/share", ".config", ".cache"):
            put(self.path(base, core.APP_ID, "keep"))

    def two_account_setup(self):
        self.defaults()
        for sub in ("data", "config", "cache"):
            put(self.path(".local/share/proton-authenticator-account2", sub, core.APP_ID, "db"))
        put(self.path(".config/proton-auth-tabs/names.json"),
            json.dumps({"Account 1": "Work", "Account 2": "Home"}))
        put(self.path(".config/proton-auth-tabs/current"), "Account 2")


class Storage(Base):
    def test_fresh_home_has_one_tab(self):
        s = self.store()
        self.assertEqual(s.tabs(), [core.FIRST])
        self.assertEqual(s.current(), core.FIRST)

    def test_add_many_private_folders(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        s = self.store()
        keys = [s.add() for _ in range(25)]
        self.assertEqual(s.tabs(), [core.FIRST, *keys])
        self.assertEqual([s.label(k) for k in keys[:2]], ["Account 2", "Account 3"])
        for p in (s.tool, s.root, s.account_root(keys[0]),
                  *(os.path.join(s.account_root(keys[0]), d) for d in ("data", "config", "cache"))):
            self.assertEqual(mode(p), 0o700, p)
        envs = {s.env_for(k)["XDG_DATA_HOME"] for k in keys}
        self.assertEqual(len(envs), 25)

    def test_account1_environment_is_untouched(self):
        env = self.store().env_for(core.FIRST)
        self.assertNotIn("XDG_DATA_HOME", env)

    def test_rename_and_reset(self):
        s = self.store()
        k = s.add()
        s.rename(k, "  My\n  shop " + "x" * 80)
        self.assertTrue(s.label(k).startswith("My shop x"))
        self.assertEqual(len(s.label(k)), core.MAX_LABEL)
        s.rename(k, "   ")
        self.assertEqual(s.label(k), "Account 2")
        self.assertRaises(core.Refused, s.rename, "nope", "a")

    def test_current_is_saved_and_bad_values_fall_back(self):
        s = self.store()
        k = s.add()
        s.set_current(k)
        self.assertEqual(self.store().current(), k)
        put(os.path.join(s.state, "current"), "../../x")
        self.assertEqual(s.current(), core.FIRST)

    def test_atomic_state_files(self):
        s = self.store()
        s.set_current(core.FIRST)
        s.rename(core.FIRST, "A")
        self.assertEqual(sorted(os.listdir(s.state)), ["current", "names.json"])
        self.assertEqual(mode(os.path.join(s.state, "names.json")), 0o600)

    def test_broken_names_file_is_kept(self):
        s = self.store()
        put(os.path.join(s.state, "names.json"), "{broken")
        s.rename(core.FIRST, "A")
        with open(os.path.join(s.state, "names.json.bak")) as f:
            self.assertEqual(f.read(), "{broken")

    def test_window_state_goes_to_one_account(self):
        s = self.store()
        k = s.add()
        s.write_window_state(k, {"width": 1})
        self.assertTrue(os.path.isfile(os.path.join(
            s.account_root(k), "config", core.APP_ID, ".window-state.json")))
        self.assertFalse(os.path.exists(self.path(".config", core.APP_ID)))


class Migration(Base):
    def test_two_account_setup_keeps_working_without_moving_anything(self):
        self.two_account_setup()
        before = snapshot(self.home)
        s = self.store()
        self.assertEqual(s.tabs(), [core.FIRST, core.SECOND])
        self.assertEqual([s.label(k) for k in s.tabs()], ["Work", "Home"])
        self.assertEqual(s.current(), core.SECOND)
        env = s.env_for(core.SECOND)
        base = os.path.join(s.share, "proton-authenticator-account2")
        for var, sub in (("XDG_DATA_HOME", "data"), ("XDG_CONFIG_HOME", "config"),
                         ("XDG_CACHE_HOME", "cache")):
            self.assertEqual(env[var], os.path.join(base, sub))
        s.env_for(core.FIRST)
        self.assertEqual(snapshot(self.home), before)

    def test_new_tab_after_old_setup_is_number_three(self):
        self.two_account_setup()
        s = self.store()
        self.assertEqual(s.label(s.add()), "Account 3")


class Removal(Base):
    def test_remove_own_tab_only(self):
        self.two_account_setup()
        s = self.store()
        a, b = s.add(), s.add()
        put(os.path.join(s.account_root(a), "data", core.APP_ID, "db"))
        put(os.path.join(s.account_root(b), "data", core.APP_ID, "db"))
        s.rename(a, "gone")
        s.set_current(a)
        other = {p: v for p, v in snapshot(self.home).items()
                 if a not in p and "/.config/proton-auth-tabs" not in p}
        s.remove(a)
        self.assertEqual(s.tabs(), [core.FIRST, core.SECOND, b])
        self.assertEqual(s.current(), core.FIRST)
        self.assertNotIn(a, s._names())
        self.assertEqual({p: v for p, v in snapshot(self.home).items()
                          if "/.config/proton-auth-tabs" not in p}, other)

    def test_remove_legacy_second_account(self):
        self.two_account_setup()
        s = self.store()
        s.remove(core.SECOND)
        self.assertEqual(s.tabs(), [core.FIRST])
        self.assertFalse(os.path.lexists(s.legacy))
        self.assertTrue(os.path.isfile(self.path(".local/share", core.APP_ID, "keep")))

    def test_first_and_bad_names_refused(self):
        self.defaults()
        s = self.store()
        s.add()
        before = snapshot(self.home)
        for key in (core.FIRST, "", None, ".", "..", "/", self.home, core.APP_ID,
                    "tab-../../../x", "tab-" + "0" * 16, core.SECOND):
            self.assertRaises(core.Refused, s.remove, key)
        self.assertEqual(snapshot(self.home), before)

    def outside(self):
        put(os.path.join(self.tmp, "outside", "data", "precious"))
        return os.path.join(self.tmp, "outside")

    def test_symlinked_tab_folder_refused(self):
        s = self.store()
        k = s.add()
        folder = s.account_root(k)
        moved = os.path.join(self.tmp, "moved")
        os.rename(folder, moved)
        os.symlink(moved, folder)
        self.assertRaises(core.Refused, s.remove, k)
        self.assertTrue(os.path.isfile(os.path.join(moved, core.MARKER)))

    def test_symlinked_parent_refused(self):
        s = self.store()
        k = s.add()
        moved = os.path.join(self.tmp, "moved")
        os.rename(s.tool, moved)
        os.symlink(moved, s.tool)
        self.assertRaises(core.Refused, s.remove, k)
        self.assertTrue(os.path.isfile(os.path.join(moved, "accounts", k, core.MARKER)))

    def test_symlinked_legacy_folder_refused(self):
        outside = self.outside()
        os.makedirs(self.path(".local/share"))
        os.symlink(outside, self.path(".local/share/proton-authenticator-account2"))
        s = self.store()
        self.assertRaises(core.Refused, s.remove, core.SECOND)
        self.assertTrue(os.path.isfile(os.path.join(outside, "data", "precious")))

    def test_links_inside_are_removed_not_followed(self):
        self.defaults()
        outside = self.outside()
        s = self.store()
        k = s.add()
        os.symlink(outside, os.path.join(s.account_root(k), "data", "link"))
        os.symlink(self.path(".config", core.APP_ID), os.path.join(s.account_root(k), "top"))
        s.remove(k)
        self.assertTrue(os.path.isfile(os.path.join(outside, "data", "precious")))
        self.assertTrue(os.path.isfile(self.path(".config", core.APP_ID, "keep")))

    def test_folder_without_marker_is_not_a_tab(self):
        s = self.store()
        s.add()
        stray = os.path.join(s.root, "tab-" + "a" * 16)
        put(os.path.join(stray, "file"))
        self.assertNotIn(os.path.basename(stray), s.tabs())
        self.assertRaises(core.Refused, s.remove, os.path.basename(stray))
        self.assertTrue(os.path.exists(stray))

    def test_overlap_with_default_folder_refused(self):
        s = self.store()
        k = s.add()
        put(os.path.join(s.account_root(k), "data", core.APP_ID, "db"))
        # the session itself points at this tab's folder
        s = self.store(XDG_DATA_HOME=os.path.join(s.account_root(k), "data"))
        self.assertRaises(core.Refused, s.remove, k)
        self.assertTrue(os.path.exists(s.account_root(k)))

    def test_unexpected_item_in_legacy_folder_refused(self):
        self.two_account_setup()
        s = self.store()
        put(os.path.join(s.legacy, "my-notes.txt"))
        self.assertRaises(core.Refused, s.remove, core.SECOND)
        self.assertTrue(os.path.isfile(os.path.join(s.legacy, "data", core.APP_ID, "db")))

    def test_already_deleted_folder_is_forgotten(self):
        self.two_account_setup()
        s = self.store()
        shutil.rmtree(s.legacy)
        s.remove(core.SECOND)
        self.assertEqual(s.tabs(), [core.FIRST])


class Processes(Base):
    def app(self):
        path = os.path.join(self.tmp, "pat-fake-zz")
        put(path, "#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n")
        os.chmod(path, 0o755)
        return path

    def test_only_the_started_process_is_stopped(self):
        app = self.app()
        mine, theirs = subprocess.Popen([app]), subprocess.Popen([app])
        self.addCleanup(lambda: (theirs.kill(), theirs.wait(), mine.kill(), mine.wait()))
        time.sleep(0.5)
        self.assertEqual(core.other_copies(app, mine.pid), [theirs.pid])
        self.assertTrue(core.stop_started(mine, app))
        self.assertIsNotNone(mine.poll())
        self.assertIsNone(theirs.poll())


class Scripts(Base):
    def run_script(self, name, *args):
        env = {"HOME": self.home, "PATH": "/usr/bin:/bin"}
        return subprocess.run(["bash", os.path.join(ROOT, name), *args], env=env,
                              capture_output=True, text=True, check=True)

    def test_install_and_uninstall_leave_data_alone(self):
        self.two_account_setup()
        s = self.store()
        s.add()
        put(self.path(".local/bin/proton-auth-tabs"), "old personal script")
        data = lambda: {p: v for p, v in snapshot(self.home).items()
                        if core.APP_ID in p or "account2" in p or "/accounts" in p
                        or "/.config/proton-auth-tabs" in p}
        before = data()
        self.run_script("install.sh", "--with-updater")
        link = self.path(".local/bin/proton-auth-tabs")
        self.assertTrue(os.path.islink(link))
        with open(link + ".bak") as f:
            self.assertEqual(f.read(), "old personal script")
        self.run_script("install.sh", "--with-updater")
        self.run_script("uninstall.sh")
        for gone in (".local/bin/proton-auth-tabs", ".local/bin/proton-auth-update",
                     ".local/lib/proton-auth-tabs", ".local/share/applications/proton-auth-tabs.desktop"):
            self.assertFalse(os.path.lexists(self.path(gone)), gone)
        self.assertEqual(data(), before)


if __name__ == "__main__":
    unittest.main()
