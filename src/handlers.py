# Event handlers for chat input, attachments, drag and drop, history, and export
import logging
import os
import time
from typing import Optional

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

import display
import flm


def _show_alert(app, heading: str, body: str) -> None:
    dialog = Adw.AlertDialog.new(heading, body)
    dialog.add_response("ok", "OK")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")
    dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    dialog.present(app.win)


def on_key_pressed(
    app,
    ctrl: Gtk.EventControllerKey,
    keyval: int,
    keycode: int,
    state: Gdk.ModifierType,
) -> bool:
    if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
        if state & Gdk.ModifierType.SHIFT_MASK:
            buffer = app.entry.get_buffer()
            buffer.insert_at_cursor("\n")
            return True
        on_send(app, None)
        return True
    return False


def on_send(app, widget: Optional[Gtk.Widget]) -> None:
    if app.is_sending:
        display.cancel_ai_task(app)
        return

    buffer = app.entry.get_buffer()
    start, end = buffer.get_bounds()
    text = buffer.get_text(start, end, True).strip()

    if not text and not app.selected_attachments:
        return

    if not app.current_session_id:
        app.current_session_id = str(int(time.time()))

    app.is_sending = True

    # Lock input controls during generation while keeping Stop button active
    app.input_scroll.set_sensitive(False)
    app.btn_attach.set_sensitive(False)
    app.btn_send.set_icon_name("process-stop-symbolic")
    app.btn_send.set_tooltip_text("Stop Generation")

    app.set_entry_locked(True)
    if hasattr(app, "update_shortcuts_sensitivity"):
        app.update_shortcuts_sensitivity()

    app.run_task(app._on_send_async(text, app.selected_attachments.copy()))
    app.selected_attachments = []
    app.update_thumbnail()


def _add_attachment_paths(app, paths: list[str]) -> bool:
    added_any = False
    added_any_exceeded = False

    for path in paths:
        if len(app.selected_attachments) >= 3:
            added_any_exceeded = True
            break

        if not path or not os.path.isfile(path):
            continue

        is_img = path.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        if is_img and not app.is_current_model_vlm():
            _show_alert(
                app,
                "Vision Model Required",
                "The current model does not support images. Switch to a vision model (VLM) or attach a text/code file instead.",
            )
            continue

        name = os.path.basename(path)
        att_type = "image" if is_img else "text"
        if not any(att["path"] == path for att in app.selected_attachments):
            app.selected_attachments.append({"path": path, "name": name, "type": att_type})
            added_any = True

    if added_any:
        app.update_thumbnail()

    if added_any_exceeded:
        _show_alert(
            app,
            "Attachment Limit Reached",
            "You can only select up to 3 attachments at once. Some files were not added.",
        )

    return added_any


def on_attach_clicked(app, btn) -> None:
    if len(app.selected_attachments) >= 3:
        _show_alert(
            app,
            "Attachment Limit Reached",
            "You can only select up to 3 attachments at once.",
        )
        return

    app.btn_attach.set_sensitive(False)
    dialog = Gtk.FileDialog.new()
    dialog.set_title("Select Files")

    file_filter = Gtk.FileFilter()
    file_filter.set_name("Supported Files")

    if app.is_current_model_vlm():
        for mime in ("image/png", "image/jpeg", "image/webp"):
            file_filter.add_mime_type(mime)
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            file_filter.add_pattern(pat)

    file_filter.add_mime_type("text/plain")
    for pat in (
        "*.txt", "*.py", "*.cpp", "*.c", "*.h", "*.sh",
        "*.js", "*.ts", "*.css", "*.json", "*.md", "*.html",
    ):
        file_filter.add_pattern(pat)

    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(file_filter)
    dialog.set_filters(filters)
    dialog.set_default_filter(file_filter)

    def on_done(d, res):
        app.btn_attach.set_sensitive(app.is_current_model_ready_for_attach())
        try:
            files_model = d.open_multiple_finish(res)
        except GLib.Error:
            return
        if not files_model:
            return
        paths = []
        for i in range(files_model.get_n_items()):
            f = files_model.get_item(i)
            p = f.get_path() if f else None
            if p:
                paths.append(p)
        _add_attachment_paths(app, paths)

    dialog.open_multiple(app.win, None, on_done)


def on_allow_switch_toggled(app, action, value) -> None:
    new_state = not action.get_state().get_boolean()

    if new_state:
        dialog = Adw.AlertDialog.new(
            "Enable Model Switching?",
            "Allowing model switching lets you change the active model mid chat, which will reload the model server. Continue?",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("enable", "Enable")
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("enable", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, r: complete_switch_toggle(app, action, r))
        dialog.present(app.win)
    else:
        complete_switch_toggle(app, action, "enable")


def complete_switch_toggle(app, action, response: str) -> None:
    if response == "enable":
        new_state = not action.get_state().get_boolean()
        action.set_state(GLib.Variant.new_boolean(new_state))
        app.allow_mid_chat_switch = new_state
        app.update_model_ui()


def on_history_row_activated(app, listbox, row) -> None:
    if hasattr(app, "nav_list") and app.nav_list:
        app.nav_list.unselect_all()

    session_id = getattr(row, "session_id", None)
    if not session_id:
        return

    if app.current_session_id == session_id:
        return

    if (
        flm.is_model_in_memory(app.server_process)
        or app.server_process
        or (app.current_model and app.current_model != "none")
    ):
        dialog = Adw.AlertDialog.new(
            "Switch Chat?",
            "Switching chats will unload the current model and close this session. Continue?",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("switch", "Switch")
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("switch", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect(
            "response", lambda d, r: on_switch_dialog_response(app, d, r, session_id)
        )
        dialog.present(app.win)
    else:
        app.run_task(app.load_session(session_id))


def on_switch_dialog_response(app, dialog, response: str, session_id: str) -> None:
    if response == "switch":
        if hasattr(app, "nav_list"):
            app.nav_list.unselect_all()
        display.cancel_ai_task(app)
        app.execute_eject()
        app.run_task(app.load_session(session_id))
    else:
        if getattr(app, "is_welcome_screen", False):
            if hasattr(app, "nav_list") and app.nav_list:
                app.nav_list.select_row(app.nav_list.get_row_at_index(0))
            app.history_list.unselect_all()
        elif app.current_session_id:
            for row in app.history_list:
                if getattr(row, "session_id", None) == app.current_session_id:
                    app.history_list.select_row(row)
                    break
        else:
            app.history_list.unselect_all()


def on_delete_clicked(app, btn, session_id: str) -> None:
    dialog = Adw.AlertDialog.new(
        "Delete Chat?",
        "Are you sure you want to permanently delete this conversation?",
    )
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("delete", "Delete")
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.connect("response", lambda d, r: on_delete_response(app, d, r, session_id))
    dialog.present(app.win)


def on_delete_response(app, dialog, response: str, session_id: str) -> None:
    if response == "delete":
        path = os.path.join(app.history_dir, f"{session_id}.json")
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as e:
            logging.error(f"Failed to remove session file {path}: {e}")

        app.sessions_metadata = [m for m in app.sessions_metadata if m["id"] != session_id]

        fav = getattr(app, "favourited_chat", None)
        if fav is not None and str(fav) == str(session_id):
            app.favourited_chat = None
            app.save_config()

        if app.current_session_id == session_id:
            app.current_session_id = None
            app.history = []
            app.update_model_ui()
            app.show_welcome_message()
            if hasattr(app, "_show_toast"):
                app._show_toast("Chat deleted")

        app.update_history_ui()


def on_clear_history(app, action, value) -> None:
    dialog = Adw.AlertDialog.new(
        "Clear All History?",
        "This will permanently delete all saved chat sessions. Continue?",
    )
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("clear", "Clear All")
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.connect("response", lambda d, r: on_clear_history_response(app, d, r))
    dialog.present(app.win)


def on_clear_history_response(app, dialog, response: str) -> None:
    if response == "clear":
        try:
            for f in os.listdir(app.history_dir):
                if f.endswith(".json"):
                    os.remove(os.path.join(app.history_dir, f))
            app.sessions_metadata = []
            app.current_session_id = None
            app.favourited_chat = None
            app.save_config()
            app.history = []
            if hasattr(app, "_search_cache"):
                app._search_cache = {}
            app.update_model_ui()
            app.show_welcome_message()
            app.update_history_ui()
            if hasattr(app, "_show_toast"):
                app._show_toast("Chat history cleared")
        except Exception as e:
            display.add_system_message(app, f"Error clearing history: {e}")


def on_files_dropped(app, file_list) -> bool:
    if not file_list:
        return False

    if len(getattr(app, "selected_attachments", [])) >= 3:
        _show_alert(
            app,
            "Attachment Limit Reached",
            "You can only have up to 3 attachments at once.",
        )
        return False

    paths = []
    try:
        items = file_list.get_files() if hasattr(file_list, "get_files") else file_list
        if hasattr(items, "get_n_items"):
            for i in range(items.get_n_items()):
                f = items.get_item(i)
                p = f.get_path() if hasattr(f, "get_path") else None
                if p:
                    paths.append(p)
        else:
            for f in items:
                p = f.get_path() if hasattr(f, "get_path") else None
                if p:
                    paths.append(p)
    except Exception as e:
        logging.error(f"Error reading dropped files: {e}")
        return False

    if not paths:
        return False

    _add_attachment_paths(app, paths)
    return True


def on_export_clicked(app) -> None:
    if not app.history:
        return

    dialog = Gtk.FileDialog.new()
    dialog.set_title("Export Chat as Markdown")

    title = "chat"
    for msg in app.history:
        if msg.get("role") == "user":
            raw = msg.get("content", "")[:20].strip()
            cleaned = "".join(c for c in raw if c.isalnum() or c in (" ", "-", "_")).strip()
            if cleaned:
                title = cleaned.replace(" ", "_").lower()
            break

    dialog.set_initial_name(f"{title}.md")

    md_filter = Gtk.FileFilter()
    md_filter.set_name("Markdown Files")
    md_filter.add_pattern("*.md")
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(md_filter)
    dialog.set_filters(filters)
    dialog.set_default_filter(md_filter)

    def on_export_done(d, res):
        try:
            gfile = d.save_finish(res)
        except GLib.Error:
            return
        path = gfile.get_path() if gfile else None
        if not path:
            return
        try:
            md_lines = [
                f"# Chat Session: {getattr(app, 'current_model', 'Local Model')}\n"
            ]
            if getattr(app, "system_prompt", None):
                md_lines.append(f"> **System Prompt:** {app.system_prompt}\n")
            md_lines.append(f"> **Temperature:** {getattr(app, 'temperature', 0.7)}\n\n---\n")

            for msg in app.history:
                role_name = "User" if msg.get("role") == "user" else "Assistant"
                md_lines.append(f"### {role_name}\n\n{msg.get('content', '')}\n")
                if msg.get("attachments"):
                    md_lines.append("\n*Attachments:*")
                    for att in msg["attachments"]:
                        att_name = att.get("name") or os.path.basename(att.get("path", "attachment"))
                        att_type = att.get("type", "file")
                        md_lines.append(f"\n- `{att_name}` ({att_type})")
                    md_lines.append("\n")
                md_lines.append("\n---\n")

            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(md_lines))

            if hasattr(app, "_show_toast"):
                app._show_toast(f"Exported chat to {os.path.basename(path)}")
            else:
                display.add_system_message(app, f"Exported chat to {os.path.basename(path)}")
        except Exception as e:
            display.add_system_message(app, f"Failed to export chat: {e}")

    dialog.save(app.win, None, on_export_done)
