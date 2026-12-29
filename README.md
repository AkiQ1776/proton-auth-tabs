# Proton Authenticator Tabs

Tabs for Proton Authenticator on Linux, so you can use more than one account. It's a small bar on top of the app's window, and the app itself isn't changed.

Unofficial, not affiliated with Proton.

**Export or sync your codes before you try this.** It's an early release and has only been tested with a fake version of the app so far.

## How it works

Each account gets its own data folder. The app only allows one copy at a time, so switching tabs closes it and opens it again on the other account.

- **+** adds an account
- Right-click a tab or press **⋯** to rename or remove it
- Scroll or use **‹ ›** when there are many tabs

Removing a tab deletes that account's data from your PC. Codes that were never synced to a Proton account are gone for good. Account 1 is your normal Proton Authenticator data and can't be removed here.

## Install

You need X11 or XWayland, and Proton Authenticator from the `.deb`, `.rpm` or AUR package. The Flatpak and Snap don't work, AppImage is untested.

```sh
# Arch
sudo pacman -S --needed git python python-gobject gtk3 xdotool xorg-xprop
# Debian, Ubuntu
sudo apt install git python3 python3-gi gir1.2-gtk-3.0 xdotool x11-utils
# Fedora
sudo dnf install git python3 python3-gobject gtk3 xdotool xprop
```

```sh
git clone https://github.com/AkiQ1776/proton-auth-tabs.git
cd proton-auth-tabs
./install.sh
```

Close Proton Authenticator, then open "Proton Authenticator Tabs" from your app menu. `./uninstall.sh` removes it and keeps your accounts.

On Arch with `proton-authenticator-bin`, `./install.sh --with-updater` adds an update button (needs `base-devel`). It downloads the `.deb` from proton.me and checks it against Proton's checksum. Both come from the same server, so that only catches broken downloads.

## Data

- Account 1: `~/.local/share/me.proton.authenticator`, plus the same name in `~/.config` and `~/.cache`
- Other accounts: `~/.local/share/proton-auth-tabs/accounts/`
- An account from an older two-tab setup: `~/.local/share/proton-authenticator-account2/`
- Tab names: `~/.config/proton-auth-tabs/`

For backups, export your codes from the app. The folders depend on your system keyring and may not open on another PC.

## Known issues

- If you use an app lock, you have to unlock after every switch
- Only the open account syncs
- Removing a tab leaves an unused key in your system keyring
- GNOME on Wayland is untested

## Tests

```sh
python3 -B -m unittest discover -s tests -v
tests/virtual-display.sh   # needs Xvnc or Xvfb, xfwm4 and dbus-daemon
```

## License

GPL-3.0-or-later
