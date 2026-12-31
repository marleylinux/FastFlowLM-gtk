# Model discovery, downloads, removal, server readiness, and model picker UI
import asyncio
import logging
import os
import re
import shutil
import subprocess
from typing import Optional

from gi.repository import Adw, GLib, Gtk, Pango

import display
import flm
import utils


async def init_server(app) -> None:
    app.models = await asyncio.to_thread(flm.get_all_models)
    app.update_model_ui(refresh_models=False)
    if getattr(app, "sessions_metadata", None):
        app.update_history_ui()


async def refresh_models_async(app) -> None:
    app.models = await asyncio.to_thread(flm.get_all_models)
    app.update_model_ui(refresh_models=False)


async def wait_for_server(app) -> None:
    app.model_loading = True
    app.set_entry_locked(True)
    app.btn_send.set_sensitive(False)
    app.update_model_ui(refresh_models=False)

    target_model = app.current_model
    target_process = app.server_process

    for i in range(45):
        if app.current_model != target_model or app.server_process != target_process:
            app.model_loading = False
            return

        if target_process and target_process.poll() is not None:
            rc = target_process.poll()
            if rc not in (15, -15, 9, -9) and not (rc == 1 and target_model != app.current_model):
                display.clear_status_labels(app)
                err_line = flm.get_last_server_error()
                if err_line:
                    display.add_system_message(app, f"Error: Server exited with code {rc} ({err_line})")
                else:
                    display.add_system_message(app, f"Error: Server process exited with code {rc}.")
                display.add_system_message(app, "Check ~/.config/flm/server.log for details.")
            app.model_loading = False
            app.update_model_ui(refresh_models=False)
            return

        if flm.is_server_ready(target_model, server_process=target_process):
            display.add_system_message(app, f"{target_model} is ready.")
            GLib.timeout_add_seconds(2, lambda: display.clear_status_labels(app))
            app.model_loading = False
            app.update_model_ui(refresh_models=False)
            return

        if i % 5 == 0 and target_model and target_model != "none":
            display.add_system_message(app, f"Waiting for {target_model} to initialize...")

        await asyncio.sleep(1)

    display.clear_status_labels(app)
    if target_model and target_model != "none":
        display.add_system_message(
            app, "Server startup timed out. Please try loading the model again."
        )
    app.model_loading = False
    app.update_model_ui(refresh_models=False)


def confirm_download(app, model_data: dict, force: bool = False) -> None:
    if len(app.downloading_models) > 0:
        display.add_system_message(app, "A download is already in progress. Please wait.")
        return

    model_name = model_data["model"]
    heading = "Repair Model?" if force else "Download Model?"
    action_label = "Repair" if force else "Download"
    body = (
        f"Force redownload all files for {model_name}?\n\nNote: Chat and sidebar controls will stay locked while the download runs (you can cancel it anytime)."
        if force
        else f"Download {model_name} now?\n\nNote: Chat and sidebar controls will stay locked while the download runs (you can cancel it anytime)."
    )
    dialog = Adw.AlertDialog.new(heading, body)
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("download", action_label)
    dialog.set_default_response("download")
    dialog.set_close_response("cancel")
    dialog.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)
    dialog.connect("response", lambda d, r: on_download_response(app, d, r, model_name, force=force))
    dialog.present(app.win)


def on_download_response(app, dialog, response: str, model_name: str, force: bool = False) -> None:
    if response == "download":
        verb = "Repairing" if force else "Starting download"
        display.add_system_message(app, f"{verb}: {model_name}")
        app.run_task(download_model(app, model_name, force=force))


async def download_model(app, model_name: str, force: bool = False) -> None:
    app.downloading_models.add(model_name)
    cancelled = False

    row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    row_box.add_css_class("download-row")

    progress = Gtk.ProgressBar()
    progress.set_fraction(0.0)
    progress.set_show_text(True)
    progress.set_text(f"Downloading {model_name}...")
    progress.set_hexpand(True)
    progress.set_valign(Gtk.Align.CENTER)
    progress.add_css_class("suggested-action")
    row_box.append(progress)

    cancel_btn = Gtk.Button()
    cancel_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    cancel_box.append(Gtk.Image.new_from_icon_name("process-stop-symbolic"))
    cancel_box.append(Gtk.Label(label="Cancel"))
    cancel_btn.set_child(cancel_box)
    cancel_btn.add_css_class("destructive-action")
    cancel_btn.add_css_class("pill")
    cancel_btn.set_valign(Gtk.Align.CENTER)
    row_box.append(cancel_btn)

    app.chat_box.append(row_box)
    app.update_model_ui(refresh_models=False)

    process = None

    def on_cancel_clicked(_btn):
        nonlocal cancelled
        cancelled = True
        cancel_btn.set_sensitive(False)
        progress.set_text(f"Cancelling {model_name}...")
        if process and process.returncode is None:
            try:
                process.terminate()
            except Exception:
                pass

    cancel_btn.connect("clicked", on_cancel_clicked)

    try:
        env = flm._c_locale_env()
        cmd = ["stdbuf", "-oL", "-eL", "flm", "pull", model_name]
        if force:
            cmd.append("--force")
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
        )
        app.download_process = process

        downloading_started = False
        current_file = None
        pending_buf = ""

        while True:
            chunk = await process.stdout.read(1024)
            if not chunk:
                break

            pending_buf += chunk.decode("utf-8", errors="ignore")
            parts = re.split(r"[\r\n]+", pending_buf)
            pending_buf = parts.pop() if parts else ""

            for line in parts:
                file_match = re.search(r"Downloading\s+(?!:)([^\s:]+)", line)
                if file_match:
                    candidate = os.path.basename(file_match.group(1).rstrip(".,"))
                    if candidate and not candidate.endswith("%"):
                        current_file = candidate
                        progress.set_text(f"Downloading {model_name} ({current_file})...")
                match = re.search(r"Downloading:\s+(\d+(?:\.\d+)?)%", line)
                if match:
                    downloading_started = True
                    percent = min(1.0, max(0.0, float(match.group(1)) / 100.0))
                    progress.set_fraction(percent)
                    if current_file:
                        progress.set_text(f"Downloading {model_name} ({current_file}): {match.group(1)}%")
                    else:
                        progress.set_text(f"Downloading {model_name}: {match.group(1)}%")
                elif "Download completed" in line and downloading_started:
                    progress.set_text(
                        f"Finished {current_file}..." if current_file else "Download completed"
                    )
                    progress.set_fraction(1.0)

        await process.wait()
        if cancelled:
            display.add_system_message(app, f"Cancelled download for {model_name}.")
            if hasattr(app, "_show_toast"):
                app._show_toast(f"Cancelled {model_name} download")
        elif process.returncode == 0:
            display.add_system_message(app, f"Successfully downloaded {model_name}")
            app.current_model = model_name
            if app.history:
                app.save_session()
            display.add_system_message(app, f"Starting {model_name}...")
            app.server_process = flm.start_flm_serve(
                model_name, app.server_process, pmode=app.power_mode, ctx_len=app.context_len
            )
            app.run_task(wait_for_server(app))
        else:
            display.add_system_message(app, f"Failed to download {model_name}")
    except asyncio.CancelledError:
        if process and process.returncode is None:
            try:
                process.terminate()
            except Exception:
                pass
        raise
    except Exception as e:
        display.add_system_message(app, f"Download error: {e}")
    finally:
        app.download_process = None
        app.downloading_models.discard(model_name)
        if row_box.get_parent() == app.chat_box:
            app.chat_box.remove(row_box)
        app.models = await asyncio.to_thread(flm.get_all_models)
        app.update_model_ui(refresh_models=False)


def _set_model_button_content(app, label_text: str, is_vlm: bool = False) -> None:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    if is_vlm:
        eye_icon = Gtk.Image.new_from_icon_name("view-reveal-symbolic")
        eye_icon.add_css_class("vlm-inline-icon")
        box.append(eye_icon)
    lbl = Gtk.Label(label=label_text)
    lbl.set_ellipsize(Pango.EllipsizeMode.END)
    lbl.set_max_width_chars(28)
    box.append(lbl)
    app.model_btn.set_child(box)


def update_model_ui(app, refresh_models: bool = False) -> None:
    if refresh_models:
        app.models = flm.get_all_models()

    is_downloading_any = len(app.downloading_models) > 0
    download_msg = "Please wait for the current download to complete."

    app.btn_new.set_sensitive(not is_downloading_any)
    app.history_list.set_sensitive(not is_downloading_any)
    if hasattr(app, "nav_list") and app.nav_list:
        app.nav_list.set_sensitive(not is_downloading_any)
    if is_downloading_any:
        app.btn_new.set_tooltip_text(download_msg)
        app.history_list.set_tooltip_text(download_msg)
        if hasattr(app, "nav_list") and app.nav_list:
            app.nav_list.set_tooltip_text(download_msg)
        app.sidebar_box.set_tooltip_text(download_msg)
    else:
        app.btn_new.set_tooltip_text("New Chat (Ctrl+N)")
        app.history_list.set_tooltip_text(None)
        if hasattr(app, "nav_list") and app.nav_list:
            app.nav_list.set_tooltip_text(None)
        app.sidebar_box.set_tooltip_text(None)

    if app.current_model and app.current_model != "none":
        model_data = next((m for m in app.models if m["model"] == app.current_model), None)
        is_vlm = bool(model_data and model_data.get("vlm", False))
        _set_model_button_content(app, app.current_model, is_vlm=is_vlm)
    else:
        _set_model_button_content(app, "Select a model to start", is_vlm=False)

    app.model_btn.set_sensitive(
        not is_downloading_any and not getattr(app, "is_welcome_screen", False)
    )
    if is_downloading_any:
        app.model_btn.set_tooltip_text(download_msg)
    elif getattr(app, "is_welcome_screen", False):
        app.model_btn.set_tooltip_text("Start a new chat to select a model.")
    else:
        app.model_btn.set_tooltip_text("Select Model")

    is_running = (
        flm.is_server_ready(app.current_model, server_process=getattr(app, "server_process", None))
        if app.current_model
        else False
    )
    ram_ok = flm.has_sufficient_ram()
    has_model = app.current_model is not None and app.current_model != "none"

    is_current_installed = False
    if has_model:
        m_data = next((m for m in app.models if m["model"] == app.current_model), None)
        is_current_installed = m_data is not None and m_data.get("installed", False)

    is_input_allowed = (
        has_model
        and is_current_installed
        and not is_downloading_any
        and is_running
        and not getattr(app, "is_welcome_screen", False)
        and not getattr(app, "is_sending", False)
    )

    if not getattr(app, "is_sending", False):
        app.set_entry_locked(
            not is_input_allowed,
            "Start a new chat to begin"
            if getattr(app, "is_welcome_screen", False)
            else "Please wait...",
        )
        app.btn_send.set_sensitive(is_input_allowed)
    app.btn_attach.set_sensitive(
        app.is_current_model_capable()
        and is_current_installed
        and not is_downloading_any
        and is_running
        and not getattr(app, "is_sending", False)
    )

    if is_downloading_any:
        app.entry.set_tooltip_text(download_msg)
        app.btn_send.set_tooltip_text(download_msg)
    elif has_model and is_current_installed and not is_running:
        app.entry.set_tooltip_text("Model is unloaded. Click the Load button in the header bar to load it.")
        app.btn_send.set_tooltip_text("Load model to send messages")
    else:
        app.entry.set_tooltip_text("Type your message here")
        if not getattr(app, "is_sending", False):
            app.btn_send.set_tooltip_text("Send message")

    if not app.allow_mid_chat_switch and app.history:
        app.model_btn.set_sensitive(False)
        app.model_btn.set_tooltip_text("Model locked in memory during active conversation.")
    elif not ram_ok and not is_running:
        app.model_btn.set_sensitive(False)
        app.model_btn.set_tooltip_text("System RAM is critically low. Free memory to load models.")

    popover = Gtk.Popover()
    main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    header_label = Gtk.Label(label="AVAILABLE MODELS")
    header_label.add_css_class("model-picker-header")
    header_label.set_xalign(0.0)
    main_box.append(header_label)

    main_box.append(Gtk.Separator())

    scrolled = Gtk.ScrolledWindow()
    scrolled.set_min_content_height(350)
    scrolled.set_min_content_width(340)
    main_box.append(scrolled)

    listbox = Gtk.ListBox()
    listbox.add_css_class("model-picker-list")
    listbox.set_selection_mode(Gtk.SelectionMode.NONE)

    base_dir = os.path.dirname(os.path.abspath(__file__))

    for m in app.models:
        model_name = m["model"]
        is_installed = m.get("installed", False)
        is_downloading = model_name in app.downloading_models
        is_vlm = m.get("vlm", False)
        is_active = app.current_model == model_name

        row = Gtk.ListBoxRow()
        row.add_css_class("model-picker-row")
        if is_active:
            row.add_css_class("selected-model-row")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_top(8)
        box.set_margin_bottom(8)

        logo_file = utils.get_model_logo_file(model_name)
        logo_loaded = False
        if logo_file:
            logo_path = os.path.join(base_dir, "assets", logo_file)
            if os.path.exists(logo_path):
                icon = Gtk.Image.new_from_file(logo_path)
                icon.set_pixel_size(24)
                icon.add_css_class("model-logo-img")
                box.append(icon)
                logo_loaded = True

        if not logo_loaded:
            icon_name = "view-reveal-symbolic" if is_vlm else "computer-symbolic"
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.add_css_class("model-icon")
            box.append(icon)

        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        content_box.set_hexpand(True)

        name_label = Gtk.Label(label=model_name)
        name_label.add_css_class("model-name-label")
        name_label.set_xalign(0.0)
        name_label.set_ellipsize(Pango.EllipsizeMode.END)
        name_label.set_max_width_chars(28)
        content_box.append(name_label)

        badges_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        if is_active:
            active_badge = Gtk.Label(label="Active")
            active_badge.add_css_class("model-badge")
            active_badge.add_css_class("badge-active")
            badges_box.append(active_badge)

        if is_installed:
            inst_badge = Gtk.Label(label="Installed")
            inst_badge.add_css_class("model-badge")
            inst_badge.add_css_class("badge-installed")
            badges_box.append(inst_badge)
        elif is_downloading:
            dl_badge = Gtk.Label(label="Downloading...")
            dl_badge.add_css_class("model-badge")
            dl_badge.add_css_class("badge-downloading")
            badges_box.append(dl_badge)
        else:
            avail_badge = Gtk.Label(label="Available")
            avail_badge.add_css_class("model-badge")
            avail_badge.add_css_class("badge-available")
            badges_box.append(avail_badge)

        if is_vlm:
            vlm_badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            vlm_badge.add_css_class("model-badge")
            vlm_badge.add_css_class("badge-vlm")
            vlm_ic = Gtk.Image.new_from_icon_name("view-reveal-symbolic")
            vlm_ic.set_pixel_size(11)
            vlm_badge.append(vlm_ic)
            vlm_badge.append(Gtk.Label(label="Vision"))
            badges_box.append(vlm_badge)

        content_box.append(badges_box)
        box.append(content_box)

        right_area = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right_area.set_valign(Gtk.Align.CENTER)

        if is_downloading:
            if hasattr(Adw, "Spinner"):
                spinner = Adw.Spinner()
            else:
                spinner = Gtk.Spinner()
                spinner.start()
            right_area.append(spinner)
            row.set_sensitive(False)
            name_label.add_css_class("dim-label")
        elif is_active:
            check_icon = Gtk.Image.new_from_icon_name("object-select-symbolic")
            check_icon.add_css_class("model-check-icon")
            right_area.append(check_icon)
        else:
            if is_installed:
                info_btn = Gtk.Button.new_from_icon_name("dialog-information-symbolic")
                info_btn.add_css_class("flat")
                info_btn.add_css_class("info-btn")
                info_btn.set_tooltip_text("Model Details")
                info_btn.connect("clicked", lambda _b, m_data=m: show_model_info(app, m_data))
                right_area.append(info_btn)

                del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                del_btn.add_css_class("flat")
                del_btn.add_css_class("delete-btn")
                del_btn.set_tooltip_text("Delete Model")
                del_btn.connect(
                    "clicked", lambda _b, m_data=m: confirm_delete(app, m_data, popover)
                )
                right_area.append(del_btn)
            else:
                dl_btn = Gtk.Button.new_from_icon_name("folder-download-symbolic")
                dl_btn.add_css_class("flat")
                dl_btn.add_css_class("download-btn")
                dl_btn.set_tooltip_text("Download Model")
                dl_btn.connect(
                    "clicked",
                    lambda _b, m_data=m: confirm_download_from_btn(app, m_data, popover),
                )
                right_area.append(dl_btn)
                name_label.add_css_class("uninstalled-model-label")

        box.append(right_area)
        row.set_child(box)
        listbox.append(row)

    listbox.connect("row-activated", lambda lb, r: on_row_activated(app, lb, r, popover))

    scrolled.set_child(listbox)
    popover.set_child(main_box)
    app.model_btn.set_popover(popover)

    if hasattr(app, "update_shortcuts_sensitivity"):
        app.update_shortcuts_sensitivity()

    if hasattr(app, "update_settings_ui"):
        app.update_settings_ui()


def confirm_download_from_btn(app, model_data: dict, popover: Gtk.Popover) -> None:
    popover.popdown()
    confirm_download(app, model_data)


def show_model_info(app, model_data: dict) -> None:
    details = (
        f"Model: {model_data.get('model', 'Unknown')}\n"
        f"Installed: {'Yes' if model_data.get('installed') else 'No'}\n"
        f"Vision Support: {'Yes' if model_data.get('vlm') else 'No'}"
    )
    dialog = Adw.AlertDialog.new("Model Information", details)
    dialog.add_response("ok", "OK")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")
    dialog.present(app.win)


def confirm_delete(app, model_data: dict, popover: Gtk.Popover) -> None:
    popover.popdown()
    model_name = model_data["model"]

    dialog = Adw.AlertDialog.new(
        "Delete Model?",
        f"Are you sure you want to permanently delete {model_name}?",
    )
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("delete", "Delete")
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.connect("response", lambda d, r: on_delete_response(app, d, r, model_data))
    dialog.present(app.win)


async def delete_model_background(app, model_data: dict) -> None:
    model_name = model_data["model"]
    if app.current_model == model_name:
        app.execute_eject()

    display.add_system_message(app, f"Removing {model_name}...")

    def perform_deletion():
        res = subprocess.run(
            ["flm", "remove", model_name],
            capture_output=True,
            text=True,
            timeout=60,
            env=flm._c_locale_env(),
        )
        if res.returncode != 0:
            err_detail = (res.stderr or res.stdout or "").strip()
            raise RuntimeError(err_detail or f"flm remove exited with code {res.returncode}")

        repo_folder = None
        url = model_data.get("url") or model_data.get("file_url")
        if url:
            parts = url.split("/")
            if "huggingface.co" in url and len(parts) >= 5:
                repo_folder = parts[4]

        if repo_folder:
            models_dir = os.environ.get(
                "FLM_MODEL_PATH", os.path.expanduser("~/.config/flm/models")
            )
            target_path = os.path.join(models_dir, repo_folder)
            if os.path.exists(target_path):
                shutil.rmtree(target_path)
                return f"Purged model directory: {repo_folder}"
        return None

    try:
        purge_msg = await asyncio.to_thread(perform_deletion)
        if purge_msg:
            display.add_system_message(app, purge_msg)
        display.add_system_message(app, f"Removed {model_name}")
        if hasattr(app, "_show_toast"):
            app._show_toast(f"Removed {model_name}")
    except subprocess.TimeoutExpired:
        display.add_system_message(app, f"Timed out while removing {model_name}.")
    except Exception as e:
        logging.error(f"Model deletion failed for {model_name}: {e}")
        display.add_system_message(app, f"Failed to remove {model_name}: {e}")

    app.models = await asyncio.to_thread(flm.get_all_models)
    app.update_model_ui(refresh_models=False)


def on_delete_response(app, dialog, response: str, model_data: dict) -> None:
    if response == "delete":
        app.run_task(delete_model_background(app, model_data))


def on_row_activated(app, listbox: Gtk.ListBox, row: Gtk.ListBoxRow, popover: Gtk.Popover) -> None:
    index = row.get_index()
    if index < len(app.models):
        on_model_selected(app, None, app.models[index], popover)


def on_model_selected(app, btn: Optional[Gtk.Button], model_data: dict, popover: Gtk.Popover) -> None:
    model_name = model_data["model"]
    is_installed = model_data.get("installed", False)
    popover.popdown()

    app.current_model = model_name
    if app.history:
        app.save_session()

    if not is_installed:
        display.add_system_message(app, f"Download {model_name} before starting it.")
        confirm_download(app, model_data)
    else:
        display.add_system_message(app, f"Starting {model_name}...")
        app.server_process = flm.start_flm_serve(
            model_name, app.server_process, pmode=app.power_mode, ctx_len=app.context_len
        )
        app.run_task(wait_for_server(app))

    app.update_model_ui(refresh_models=False)
