# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
"""Account folders, saved settings and process handling. No GUI code here."""
import json
import os
import re
import secrets
import shutil
import signal
import stat
import tempfile
import time

APP_ID = "me.proton.authenticator"
APP_NAME = "proton-authenticator"
FIRST = "Account 1"    # the app's own default folders
SECOND = "Account 2"   # second account of the earlier two-tab setup
MARKER = ".proton-auth-tabs-account"
XDG = (("XDG_DATA_HOME", "data", ".local/share"),
       ("XDG_CONFIG_HOME", "config", ".config"),
       ("XDG_CACHE_HOME", "cache", ".cache"))
TAB_ID = re.compile(r"tab-[0-9a-f]{16}")
MAX_LABEL = 40


class Refused(Exception):
    """A safety check failed, so nothing was done."""


def write_atomic(path, text):
    """Write a file so that it is either the old or the new version, never half."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=folder)  # mode 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def private_dir(path):
    """Make one folder that only the owner can open. Refuses links and files."""
    try:
        os.mkdir(path, 0o700)
        os.chmod(path, 0o700)  # not affected by umask
    except FileExistsError:
        if os.path.islink(path) or not os.path.isdir(path):
            raise Refused(f"{path} is not a normal folder")


class Store:
    def __init__(self, home=None, environ=None):
        self.home = os.path.abspath(home or os.path.expanduser("~"))
        if self.home == "/" or not os.path.isdir(self.home):
            raise Refused("No usable home folder")
        self.environ = dict(os.environ if environ is None else environ)
        self.state = os.path.join(self.home, ".config", "proton-auth-tabs")
        # ~/.local/share itself may be a link to another disk; nothing below it may be.
        self.share = os.path.realpath(os.path.join(self.home, ".local", "share"))
        self.legacy = os.path.join(self.share, "proton-authenticator-account2")
        self.tool = os.path.join(self.share, "proton-auth-tabs")
        self.root = os.path.join(self.tool, "accounts")

    # ----- tabs -----

    def _marker(self, key):
        """The marker of a tab this tool created, or None."""
        if not TAB_ID.fullmatch(key):
            return None
        folder = os.path.join(self.root, key)
        marker = os.path.join(folder, MARKER)
        if any(os.path.islink(p) for p in (self.tool, self.root, folder, marker)):
            return None
        try:
            if not stat.S_ISREG(os.lstat(marker).st_mode):
                return None
            with open(marker, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("id") != key or not isinstance(data.get("number"), int):
            return None
        return data

    def _has_second(self):
        return (os.path.lexists(self.legacy) or SECOND in self._names()
                or self._read_current() == SECOND)

    def _own_tabs(self):
        try:
            names = os.listdir(self.root)
        except OSError:
            return []
        found = [(m["number"], k) for k in names for m in [self._marker(k)] if m]
        return sorted(found)

    def tabs(self):
        keys = [FIRST] + ([SECOND] if self._has_second() else [])
        return keys + [k for _n, k in self._own_tabs()]

    def default_label(self, key):
        if key in (FIRST, SECOND):
            return key
        marker = self._marker(key)
        return f"Account {marker['number']}" if marker else "Account"

    # ----- names and current tab -----

    def _names(self):
        try:
            with open(os.path.join(self.state, "names.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str) and v}

    def _save_names(self, names):
        path = os.path.join(self.state, "names.json")
        try:  # keep a copy of a file we cannot read instead of silently losing it
            with open(path, encoding="utf-8") as f:
                if not isinstance(json.load(f), dict):
                    raise ValueError
        except ValueError:
            shutil.copyfile(path, path + ".bak")
        except OSError:
            pass
        write_atomic(path, json.dumps(names, indent=1))

    def label(self, key):
        return self._names().get(key) or self.default_label(key)

    def rename(self, key, text):
        if key not in self.tabs():
            raise Refused("No such tab")
        text = " ".join(text.split())[:MAX_LABEL]
        names = self._names()
        if text:
            names[key] = text
        else:
            names.pop(key, None)  # empty name restores the default
        self._save_names(names)

    def _read_current(self):
        try:
            with open(os.path.join(self.state, "current"), encoding="utf-8") as f:
                return f.read().strip()
        except (OSError, ValueError):
            return ""

    def current(self):
        key = self._read_current()
        return key if key in self.tabs() else FIRST

    def set_current(self, key):
        write_atomic(os.path.join(self.state, "current"), key)

    # ----- folders -----

    def account_root(self, key):
        """The folder holding one extra account. None for Account 1."""
        if key == SECOND:
            return self.legacy
        if TAB_ID.fullmatch(key):
            return os.path.join(self.root, key)
        return None

    def add(self):
        number = max([2 if self._has_second() else 1] + [n for n, _k in self._own_tabs()]) + 1
        os.makedirs(self.share, mode=0o700, exist_ok=True)
        private_dir(self.tool)
        private_dir(self.root)
        key = "tab-" + secrets.token_hex(8)
        folder = os.path.join(self.root, key)
        os.mkdir(folder, 0o700)
        os.chmod(folder, 0o700)
        for _var, sub, _default in XDG:
            private_dir(os.path.join(folder, sub))
        write_atomic(os.path.join(folder, MARKER), json.dumps({"id": key, "number": number}))
        return key

    def env_for(self, key):
        """Environment for starting the app on one tab. Creates missing folders."""
        if key not in self.tabs():
            raise Refused("No such tab")
        env = dict(self.environ)
        if key == FIRST:
            return env  # exactly what the app would get from the menu
        folder = self.account_root(key)
        os.makedirs(self.share, mode=0o700, exist_ok=True)
        if key == SECOND:
            # the old two-tab setup is used as it is, even if the user linked it elsewhere
            os.makedirs(folder, mode=0o700, exist_ok=True)
        for var, sub, _default in XDG:
            env[var] = os.path.join(folder, sub)
            if not os.path.isdir(env[var]):
                private_dir(env[var])
        return env

    def app_config_dir(self, key):
        env = self.env_for(key)
        base = env.get("XDG_CONFIG_HOME") or os.path.join(self.home, ".config")
        return os.path.join(base, APP_ID)

    def write_window_state(self, key, state):
        folder = self.app_config_dir(key)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        write_atomic(os.path.join(folder, ".window-state.json"),
                     json.dumps({"main": state}, indent=2))

    # ----- removal -----

    def _protected(self):
        """The app's default folders. Removing a tab must never reach them."""
        paths = []
        for var, _sub, default in XDG:
            for base in (os.path.join(self.home, default), self.environ.get(var)):
                if base:
                    paths.append(os.path.realpath(os.path.join(base, APP_ID)))
        return paths

    def remove(self, key):
        """Delete one extra account for good."""
        if key == FIRST:
            raise Refused("Account 1 uses the app's own folders and is never deleted here")
        if key == SECOND:
            parts, name = [], os.path.basename(self.legacy)
        elif TAB_ID.fullmatch(key or ""):
            parts, name = ["proton-auth-tabs", "accounts"], key
        else:
            raise Refused("Not a tab name")
        if key not in self.tabs():
            raise Refused("No such tab")

        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fds = [os.open(self.share, flags)] if os.path.isdir(self.share) else []
        try:
            for part in parts:
                fds.append(os.open(part, flags, dir_fd=fds[-1]))
            try:
                info = os.stat(name, dir_fd=fds[-1], follow_symlinks=False) if fds else None
            except FileNotFoundError:
                info = None
            if info is not None:
                self._delete_folder(key, fds[-1], name, info)
        except OSError as error:
            raise Refused(f"Could not remove the folder: {error.strerror}")
        finally:
            for fd in fds:
                os.close(fd)

        names = self._names()
        if names.pop(key, None) is not None or key == SECOND:
            self._save_names(names)
        if self._read_current() == key:
            self.set_current(FIRST)

    def _delete_folder(self, key, parent_fd, name, info):
        if not stat.S_ISDIR(info.st_mode):
            raise Refused("The account folder is a link or a file")
        if info.st_uid != os.getuid():
            raise Refused("The account folder belongs to another user")
        # /proc/self/fd pins the parent, so a swapped link cannot redirect us
        target = f"/proc/self/fd/{parent_fd}/{name}"
        real = os.path.realpath(target)
        for path in self._protected():
            if os.path.commonpath([real, path]) in (real, path):
                raise Refused("The folder overlaps the app's default folders")
        entries = os.listdir(target)
        if key == SECOND:
            for entry in entries:
                if entry not in ("data", "config", "cache") or not stat.S_ISDIR(
                        os.lstat(os.path.join(target, entry)).st_mode):
                    raise Refused(f"Unexpected item in the Account 2 folder: {entry}")
        elif not self._marker(key):
            raise Refused("This folder was not created by this tool")
        # marker goes last, so a half-finished removal can be repeated
        for entry in sorted(entries, key=lambda e: e == MARKER):
            path = os.path.join(target, entry)
            if stat.S_ISDIR(os.lstat(path).st_mode):
                shutil.rmtree(path)  # does not follow links
            else:
                os.unlink(path)
        os.rmdir(name, dir_fd=parent_fd)


# ----- processes -----

def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def _processes():
    """(pid, parent, state) of this user's processes."""
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            if os.stat(f"/proc/{entry}").st_uid != os.getuid():
                continue
        except OSError:
            continue
        fields = _read(f"/proc/{entry}/stat").rpartition(b")")[2].split()
        if len(fields) > 1:
            yield int(entry), int(fields[1]), fields[0]


def is_app(pid, app):
    real = os.path.realpath(app)
    try:
        if os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)") == real:
            return True
    except OSError:
        pass
    args = _read(f"/proc/{pid}/cmdline").split(b"\0")[:2]
    if any(a and os.fsdecode(a) in (app, real) for a in args):
        return True
    names = {os.path.basename(app)[:15], os.path.basename(real)[:15]}
    return os.fsdecode(_read(f"/proc/{pid}/comm").strip()) in names


def descendants(root):
    children = {}
    for pid, parent, _state in _processes():
        children.setdefault(parent, []).append(pid)
    found, todo = [], [root]
    while todo:
        for pid in children.get(todo.pop(), []):
            found.append(pid)
            todo.append(pid)
    return found


def other_copies(app, own_pid=None):
    """Running copies of the app that this tool did not start. Read-only."""
    mine = {os.getpid()}
    if own_pid:
        mine |= {own_pid, *descendants(own_pid)}
    return [pid for pid, _parent, state in _processes()
            if pid not in mine and state != b"Z" and is_app(pid, app)]


def _alive(pid):
    return _read(f"/proc/{pid}/stat").rpartition(b")")[2].split()[:1] not in ([], [b"Z"])


def stop_started(proc, app, timeout=3.0):
    """Stop the process this tool started (and app processes below it). Nothing else."""
    if proc is None or proc.poll() is not None:
        return True
    # a launcher script may sit between us and the app
    children = [p for p in descendants(proc.pid) if is_app(p, app)]
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in children:
            if _alive(pid) and is_app(pid, app):
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
        if proc.poll() is None:
            proc.send_signal(sig)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if proc.poll() is not None and not any(_alive(p) for p in children):
                return True
            time.sleep(0.05)
    return False
