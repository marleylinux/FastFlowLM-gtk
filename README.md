<p align="center">
  <img src="src/assets/com.marley.FastFlowLM-gtk.png" width="128" height="128" alt="FastFlowLM-gtk logo" />
</p>

# FastFlowLM-gtk

GTK4 chat app for FastFlowLM. Runs local models without Electron eating all your RAM.

Powered by [FastFlowLM](https://github.com/FastFlowLM/FastFlowLM) ❤️

> [!WARNING]
> **Heads up for Arch Linux users (current `extra` repo issue):** Right now Arch's `xrt` (`2.25.0`) is ahead of `xrt-plugin-amdxdna` (`2.21.75`), which causes `flm serve` to fail with `No NPU device available` / `undefined symbol` in `libxrt_driver_xdna.so.2`. This is an upstream Arch packaging mismatch, not a bug in FastFlowLM-gtk. Once Arch pushes a rebuilt `xrt-plugin-amdxdna` matching `xrt 2.25`, starting models will work again normally. **For now you can downgrade to xrt version 1:2.21.75-14 in order to get this working.**

![FastFlowLM-gtk Demo](fastflowlm.gif)

## What it does

- Download and switch between local models from inside the app
- Drag and drop images (for vision models) and text or code files
- Syntax highlighting for code (Python, C++, bash, etc) using real GtkSourceView
- Chat history with search, favourites, and Markdown export
- Per chat system prompt, temperature, NPU power mode, and context length controls
- NPU dashboard that shows if your stuff is actually working and checks memlock
- Keyboard shortcuts for the usual things (new chat, search, copy last answer, sidebar toggle)
- Locks model loading if available system RAM is critically low
- Same switchable accent colors as my other GTK4 apps (Adwaita Default, Ryzen Red, DLSS Green, 14nm+++ Blue, Archbtw Blue, Saints Purple, Noctua Brown)

## Memory locking (memlock)

Big models need to be locked in RAM. The install script and AUR package add the right limits.d file for you.

After installing you **have** to log out and back in (or reboot) or the app will block you. It tells you this.

## Requirements

- Python 3.11+
- `gtk4` >= 4.16 + `libadwaita` >= 1.6 + `python-gobject`
- `gtksourceview5` + `libsoup3` + `python-psutil`
- `fastflowlm` + `xrt-plugin-amdxdna`
- Optional: `polkit` (`pkexec`) for the automatic memlock setup button

## Install

**Arch (easiest):**

```bash
yay -S fastflowlm-gtk
```

Or build from this repo:

```bash
git clone https://github.com/marleylinux/FastFlowLM-gtk
```
```bash
cd FastFlowLM-gtk
makepkg -si
```

**Other distros:**

```bash
git clone https://github.com/marleylinux/FastFlowLM-gtk
```
```bash
cd FastFlowLM-gtk
sudo ./install.sh
```

Then launch "FastFlowLM-gtk" from your menu or just run `fastflowlm-gtk`.

## Running without installing (for testing)

```bash
python3 src/app.py
```

## Shortcuts

- `Ctrl+N` → new chat
- `Ctrl+F` → search history
- `F9` → toggle sidebar
- `Ctrl+Shift+C` → copy last response
- `Ctrl+?` or `Ctrl+/` → show shortcuts
- `Enter` → send
- `Shift+Enter` → newline

## Uninstall

```bash
sudo ./uninstall.sh
```

It also removes the memlock config it added.

## License

MIT

---

### Check out my other repos:

| [<img src="https://raw.githubusercontent.com/marleylinux/cpupower-gtk/main/src/assets/com.marley.cpupower-gtk.png" width="48" height="48" /><br/>cpupower-gtk](https://github.com/marleylinux/cpupower-gtk) | [<img src="https://raw.githubusercontent.com/marleylinux/Ryzenadj-gtk/main/src/assets/com.marley.ryzenadj-gtk.png" width="48" height="48" /><br/>Ryzenadj-gtk](https://github.com/marleylinux/Ryzenadj-gtk) | [<img src="https://raw.githubusercontent.com/marleylinux/FastFlowLM-gtk/main/src/assets/com.marley.FastFlowLM-gtk.png" width="48" height="48" /><br/>FastFlowLM-gtk](https://github.com/marleylinux/FastFlowLM-gtk) | [<img src="https://raw.githubusercontent.com/marleylinux/arch-gtk/main/src/assets/com.marley.arch-gtk.png" width="48" height="48" /><br/>arch-gtk](https://github.com/marleylinux/arch-gtk) | [<img src="https://raw.githubusercontent.com/marleylinux/bar-gtk/main/src/assets/com.marley.bar-gtk.png" width="48" height="48" /><br/>bar-gtk](https://github.com/marleylinux/bar-gtk) | [<img src="https://raw.githubusercontent.com/marleylinux/launcher-gtk/main/src/assets/com.marley.launcher-gtk.png" width="48" height="48" /><br/>launcher-gtk](https://github.com/marleylinux/launcher-gtk) |
|---|---|---|---|---|---|
