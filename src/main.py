import asyncio
import base64
import json
import logging
import os
import re
import resource
import subprocess
import threading
from typing import Dict, List, Optional

import psutil
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, Soup

import display
import flm
import handlers
import models
import network
import sessions
import theme
import ui
import utils

APP_ID = "com.marley.FastFlowLM-gtk"
APP_NAME = "FastFlowLM-gtk"
APP_VER = "2.5.9"
REPO_URL = "https://github.com/marleylinux/FastFlowLM-gtk"
ISSUE_URL = f"{REPO_URL}/issues"
DEFAULT_PORT = 52625
BASE_URL = f"http://127.0.0.1:{DEFAULT_PORT}/v1"


class FlmChatApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win: Optional[Adw.ApplicationWindow] = None
        self.toast_overlay: Optional[Adw.ToastOverlay] = None
        self._current_toast: Optional[Adw.Toast] = None
        self.server_process: Optional[subprocess.Popen] = None
        self.download_process = None
        self.css_provider = Gtk.CssProvider()
        self.theme_css_provider = Gtk.CssProvider()
        self.ai_task: Optional[asyncio.Task] = None
        self.theme_name: str = theme.load_theme_name()
        self.models: List[Dict] = []
        self.current_model: Optional[str] = None
        self.system_prompt: str = "You are a helpful assistant."
        self.temperature: float = 0.7
        self.power_mode: str = "performance"
        self.context_len: int = 8192

        self.downloading_models = set()
        self.tasks = set()
        self.session = Soup.Session()
        self.history = []
        self.status_labels = []
        self.selected_attachments: List[dict] = []

        self.config_dir = os.path.expanduser("~/.config/flm")
        self.history_dir = os.path.join(self.config_dir, "history")
        os.makedirs(self.history_dir, exist_ok=True)
        self.current_session_id = None
        self.sessions_metadata = []
        self.allow_mid_chat_switch = False
        self.is_sending = False
        self.is_welcome_screen = True
        self.dashboard_timer_id = None
        self._dashboard_cards = []
        self.model_loading = False
        self.BASE_URL = BASE_URL
        self.favourited_chat = None
        self.load_config()

    def load_config(self) -> None:
        config_path = os.path.join(self.config_dir, "theme.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    config_data = json.load(f)
                if not isinstance(config_data, dict):
                    return
                fav = config_data.get("favourited_chat")
                if fav is None or isinstance(fav, str):
                    self.favourited_chat = fav
                pmode = config_data.get("power_mode")
                if isinstance(pmode, str) and pmode in ("powersaver", "balanced", "performance", "turbo"):
                    self.power_mode = pmode
                ctx = config_data.get("context_len")
                if isinstance(ctx, int) and not isinstance(ctx, bool) and ctx > 0:
                    self.context_len = ctx
            except Exception as e:
                logging.error(f"Error loading config: {e}")

    def save_config(self) -> None:
        config_path = os.path.join(self.config_dir, "theme.json")
        tmp_path = f"{config_path}.tmp"
        try:
            os.makedirs(self.config_dir, exist_ok=True)
            config_data = {}
            if os.path.exists(config_path):
                try:
                    with open(config_path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        config_data = loaded
                except Exception:
                    pass

            config_data["theme_name"] = self.theme_name
            config_data["favourited_chat"] = self.favourited_chat
            config_data["power_mode"] = getattr(self, "power_mode", "performance")
            config_data["context_len"] = getattr(self, "context_len", 8192)

            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)
            os.replace(tmp_path, config_path)
        except Exception as e:
            logging.error(f"Error saving config: {e}")
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass

    def _show_toast(self, message: str) -> bool:
        if self._current_toast is not None:
            try:
                self._current_toast.dismiss()
            except Exception:
                pass
        if self.toast_overlay is not None:
            toast = Adw.Toast.new(message)
            toast.set_use_markup(False)
            toast.set_timeout(2)
            self._current_toast = toast
            self.toast_overlay.add_toast(toast)
        return False

    def build_search_cache_async(self) -> None:
        sessions_meta_copy = list(self.sessions_metadata)

        def build_cache():
            cache = {}
            for meta in sessions_meta_copy:
                session_id = meta["id"]
                path = os.path.join(self.history_dir, f"{session_id}.json")
                try:
                    if os.path.exists(path):
                        with open(path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict):
                            full_text = " ".join(
                                str(msg.get("content", ""))
                                for msg in data.get("messages", [])
                                if isinstance(msg, dict)
                            )
                            cache[session_id] = full_text
                        else:
                            cache[session_id] = ""
                except Exception as e:
                    logging.error(f"Failed to cache session {session_id}: {e}")
                    cache[session_id] = ""
            return cache

        def on_cache_ready(cache):
            self._search_cache = cache
            if hasattr(self, "search_entry") and self.search_entry.get_text():
                self.on_search_changed(self.search_entry)
            return False

        def run_cache():
            cache = build_cache()
            GLib.idle_add(on_cache_ready, cache)

        threading.Thread(target=run_cache, daemon=True).start()

    def do_activate(self) -> None:
        if self.win is not None:
            self.win.present()
            return

        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.PREFER_DARK)

        display_obj = Gdk.Display.get_default()
        if display_obj:
            self.css_provider.load_from_string(utils.CSS)
            Gtk.StyleContext.add_provider_for_display(
                display_obj,
                self.css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            Gtk.StyleContext.add_provider_for_display(
                display_obj,
                self.theme_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_USER,
            )
            theme.apply_theme(self, self.theme_name)

            try:
                icon_theme = Gtk.IconTheme.get_for_display(display_obj)
                curr_dir = os.path.dirname(os.path.abspath(__file__))
                icon_theme.add_search_path(os.path.join(curr_dir, "assets"))
            except Exception as e:
                logging.debug("Failed to register local icon path: %s", e)

        soft, _hard = resource.getrlimit(resource.RLIMIT_MEMLOCK)
        if soft != resource.RLIM_INFINITY:
            self.win = Adw.ApplicationWindow(application=self)
            self.win.set_default_size(600, 500)
            self.win.set_title(APP_NAME)
            self.win.set_icon_name(APP_ID)
            self.win.add_css_class("fastflowlm-win")
            self.win.set_content(ui.build_memlock_page(self))
            self.win.present()
            return

        action_switch = Gio.SimpleAction.new_stateful(
            "allow_switch", None, GLib.Variant.new_boolean(False)
        )
        action_switch.connect("activate", self.on_allow_switch_toggled)
        self.add_action(action_switch)

        action_clear = Gio.SimpleAction.new("clear_history", None)
        action_clear.connect("activate", self.on_clear_history)
        self.add_action(action_clear)

        action_theme = Gio.SimpleAction.new_stateful(
            "theme-color",
            GLib.VariantType.new("s"),
            GLib.Variant.new_string(self.theme_name),
        )
        action_theme.connect("change-state", self.on_theme_color_changed)
        self.add_action(action_theme)

        self.win = Adw.ApplicationWindow(application=self)
        self.win.set_default_size(960, 800)
        self.win.set_title(APP_NAME)
        self.win.set_icon_name(APP_ID)
        self.win.add_css_class("fastflowlm-win")

        self.action_new_chat = Gio.SimpleAction.new("new_chat", None)
        self.action_new_chat.connect("activate", lambda _a, _p: self.on_new_chat(None))
        self.add_action(self.action_new_chat)
        self.set_accels_for_action("app.new_chat", ["<Ctrl>n"])

        self.action_search_chats = Gio.SimpleAction.new("search_chats", None)
        self.action_search_chats.connect("activate", self.on_search_chats_activated)
        self.add_action(self.action_search_chats)
        self.set_accels_for_action("app.search_chats", ["<Ctrl>f"])

        self.action_copy_last = Gio.SimpleAction.new("copy_last", None)
        self.action_copy_last.connect("activate", self.on_copy_last_activated)
        self.add_action(self.action_copy_last)
        self.set_accels_for_action("app.copy_last", ["<Ctrl><Shift>c"])

        self.action_toggle_sidebar = Gio.SimpleAction.new("toggle_sidebar", None)
        self.action_toggle_sidebar.connect(
            "activate", lambda _a, _p: self.btn_sidebar.set_active(not self.btn_sidebar.get_active())
        )
        self.add_action(self.action_toggle_sidebar)
        self.set_accels_for_action("app.toggle_sidebar", ["F9"])

        self.action_show_shortcuts = Gio.SimpleAction.new("show_shortcuts", None)
        self.action_show_shortcuts.connect("activate", self.on_show_shortcuts_activated)
        self.add_action(self.action_show_shortcuts)
        self.set_accels_for_action("app.show_shortcuts", ["<Ctrl>question", "<Ctrl>slash"])

        self.action_about = Gio.SimpleAction.new("about", None)
        self.action_about.connect("activate", self.on_about_activated)
        self.add_action(self.action_about)

        self.update_shortcuts_sensitivity()

        self.split_view = Adw.OverlaySplitView()
        self.split_view.set_min_sidebar_width(220)
        self.split_view.set_max_sidebar_width(275)
        self.split_view.set_sidebar_width_fraction(0.22)

        self.sidebar_box = ui.build_sidebar(self)
        self.split_view.set_sidebar(self.sidebar_box)

        self.main_box = ui.build_main_content(self)
        self.split_view.set_content(self.main_box)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.split_view)
        self.win.set_content(self.toast_overlay)

        menu = Gio.Menu.new()
        menu.append("Allow Mid Chat Switch", "app.allow_switch")
        menu.append("Clear All History", "app.clear_history")

        theme_menu = Gio.Menu.new()
        theme_menu.append("Adwaita Default", "app.theme-color::default")
        theme_menu.append("Ryzen Red", "app.theme-color::ryzen")
        theme_menu.append("DLSS Green", "app.theme-color::geforce")
        theme_menu.append("14nm+++ Blue", "app.theme-color::intel")
        theme_menu.append("Archbtw Blue", "app.theme-color::arch")
        theme_menu.append("Saints Purple", "app.theme-color::saints")
        theme_menu.append("Noctua Brown", "app.theme-color::noctua")

        section_theme = Gio.Menu.new()
        section_theme.append_submenu("Accent Color", theme_menu)
        menu.append_section(None, section_theme)

        menu.append("Keyboard Shortcuts", "app.show_shortcuts")

        section_about = Gio.Menu.new()
        section_about.append("About FastFlowLM-gtk", "app.about")
        menu.append_section(None, section_about)

        self.options_btn.set_menu_model(menu)

        self.update_settings_ui = lambda: ui.update_settings_ui(self)

        self.update_model_ui(refresh_models=False)
        self.show_welcome_message()

        self.win.present()

        def _on_startup_idle():
            sessions.load_history_metadata(self)
            self.run_task(self.init_server())
            return GLib.SOURCE_REMOVE

        GLib.idle_add(_on_startup_idle)

    def on_search_changed(self, entry) -> None:
        text = entry.get_text().lower().strip()

        if not hasattr(self, "_search_cache") or self._search_cache is None:
            self._search_cache = {}
            self.build_search_cache_async()

        def escape_pango(t: str) -> str:
            return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        def highlight_match(t: str, query: str) -> str:
            escaped_t = escape_pango(t)
            if not query:
                return escaped_t
            escaped_query = escape_pango(query)
            try:
                pattern = re.compile(re.escape(escaped_query), re.IGNORECASE)
                return pattern.sub(lambda m: f"<b>{m.group(0)}</b>", escaped_t)
            except Exception:
                return escaped_t

        for row in self.history_list:
            session_id = getattr(row, "session_id", None)
            meta = getattr(row, "session_meta", None)
            if not session_id or not meta:
                continue

            original_content = self._search_cache.get(session_id, "")
            content_lower = original_content.lower()
            title_text = meta.get("title", "")
            model_text = meta.get("model", "")

            title_label = getattr(row, "title_label", None)
            model_label = getattr(row, "model_label", None)
            if not title_label or not model_label:
                continue

            title_label.set_use_markup(True)
            model_label.set_use_markup(True)

            if not text:
                row.set_visible(True)
                title_label.set_markup(escape_pango(title_text))
                model_label.set_markup(escape_pango(model_text))
                continue

            matches_title = text in title_text.lower()
            matches_model = text in model_text.lower()
            matches_content = text in content_lower

            if matches_title or matches_model or matches_content:
                row.set_visible(True)
                model_label.set_markup(highlight_match(model_text, text))

                if matches_content:
                    start_idx = content_lower.find(text)
                    slice_end = min(len(original_content), start_idx + 50)
                    preview_slice = original_content[start_idx:slice_end]
                    preview_clean = " ".join(
                        preview_slice.replace("\n", " ").replace("\r", " ").replace("\t", " ").split()
                    )
                    suffix = "..." if slice_end < len(original_content) else ""
                    title_label.set_markup(highlight_match(f"{preview_clean}{suffix}", text))
                else:
                    title_label.set_markup(highlight_match(title_text, text))
            else:
                row.set_visible(False)

    def on_attach_clicked(self, btn) -> None:
        handlers.on_attach_clicked(self, btn)

    def update_thumbnail(self) -> None:
        display.update_thumbnail(self)

    def on_remove_thumbnail(self, btn) -> None:
        display.on_remove_thumbnail(self)

    def on_allow_switch_toggled(self, action, value) -> None:
        handlers.on_allow_switch_toggled(self, action, value)

    def complete_switch_toggle(self, action, response) -> None:
        handlers.complete_switch_toggle(self, action, response)

    def run_task(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def is_current_model_capable(self) -> bool:
        return self.current_model is not None and self.current_model != "none"

    def is_current_model_ready_for_attach(self) -> bool:
        if not self.is_current_model_capable() or getattr(self, "is_welcome_screen", False):
            return False
        if len(self.downloading_models) > 0 or self.is_sending:
            return False
        m_data = next((m for m in self.models if m["model"] == self.current_model), None)
        if not m_data or not m_data.get("installed", False):
            return False
        return flm.is_server_ready(self.current_model, server_process=self.server_process)

    def is_current_model_vlm(self) -> bool:
        if not self.current_model:
            return False
        model_data = next((m for m in self.models if m["model"] == self.current_model), None)
        return model_data is not None and model_data.get("vlm", False)

    def on_repair_clicked(self, btn) -> None:
        if not self.current_model:
            return
        model_data = next((m for m in self.models if m["model"] == self.current_model), None)
        if model_data:
            models.confirm_download(self, model_data, force=True)

    def on_eject_clicked(self, btn) -> None:
        if not self.current_model or self.current_model == "none":
            return

        is_running = flm.is_server_ready(self.current_model, server_process=self.server_process)
        if is_running:
            display.add_system_message(self, f"Ejecting {self.current_model} from memory...")
            if self.server_process:
                proc = self.server_process
                self.server_process = None
                threading.Thread(
                    target=flm.stop_server_process, args=(proc,), daemon=True
                ).start()
            else:
                flm.kill_existing_servers()

            self.set_entry_locked(True)
            self.btn_send.set_sensitive(False)
            self.btn_attach.set_sensitive(False)
            self.update_model_ui(refresh_models=False)
            display.add_system_message(self, f"{self.current_model} ejected.")
        else:
            display.add_system_message(self, f"Starting {self.current_model}...")
            model_data = next((m for m in self.models if m["model"] == self.current_model), None)
            if model_data:
                self.server_process = flm.start_flm_serve(
                    self.current_model,
                    self.server_process,
                    pmode=self.power_mode,
                    ctx_len=self.context_len,
                )
                self.run_task(self.wait_for_server())
                self.update_model_ui(refresh_models=False)

    def update_model_ui(self, refresh_models: bool = False) -> None:
        models.update_model_ui(self, refresh_models=refresh_models)
        has_model = self.current_model is not None and self.current_model != "none"
        self.btn_repair.set_sensitive(has_model and not getattr(self, "is_welcome_screen", False))

        if hasattr(self, "btn_eject"):
            is_current_installed = False
            if has_model:
                m_data = next((m for m in self.models if m["model"] == self.current_model), None)
                is_current_installed = m_data is not None and m_data.get("installed", False)

            if has_model and is_current_installed and not getattr(self, "is_welcome_screen", False):
                self.btn_eject.set_sensitive(False)
                if getattr(self, "model_loading", False):
                    self.btn_eject.set_icon_name("view-refresh-symbolic")
                    self.btn_eject.set_tooltip_text("Loading model...")
                else:
                    self.btn_eject.set_sensitive(True)
                    is_running = flm.is_server_ready(
                        self.current_model, server_process=self.server_process
                    )
                    if is_running:
                        self.btn_eject.set_icon_name("media-eject-symbolic")
                        self.btn_eject.set_tooltip_text("Eject model")
                    else:
                        self.btn_eject.set_icon_name("media-playback-start-symbolic")
                        self.btn_eject.set_tooltip_text("Load model")
            else:
                self.btn_eject.set_sensitive(False)
                self.btn_eject.set_icon_name("media-eject-symbolic")
                self.btn_eject.set_tooltip_text("No active model")

    def on_row_activated(self, listbox, row, popover):
        return models.on_row_activated(self, listbox, row, popover)

    def on_model_selected(self, btn, model_data, popover):
        return models.on_model_selected(self, btn, model_data, popover)

    def init_server(self):
        return models.init_server(self)

    def wait_for_server(self):
        return models.wait_for_server(self)

    def confirm_download(self, model_data, force: bool = False):
        return models.confirm_download(self, model_data, force=force)

    def on_download_response(self, dialog, response, model_name, force: bool = False):
        return models.on_download_response(self, dialog, response, model_name, force=force)

    def download_model(self, model_name, force: bool = False):
        return models.download_model(self, model_name, force=force)

    def update_history_ui(self) -> None:
        if hasattr(self, "_search_cache"):
            del self._search_cache
        self.build_search_cache_async()

        child = self.history_list.get_first_child()
        while child:
            next_child = child.get_next_sibling()
            self.history_list.remove(child)
            child = next_child

        sorted_meta = sorted(
            self.sessions_metadata,
            key=lambda m: 0
            if (self.favourited_chat is not None and str(m["id"]) == str(self.favourited_chat))
            else 1,
        )

        for meta in sorted_meta:
            row = Gtk.ListBoxRow()
            row.session_id = meta["id"]
            row.session_meta = meta

            main_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            main_box.set_margin_start(6)
            main_box.set_margin_end(4)
            main_box.set_margin_top(4)
            main_box.set_margin_bottom(4)

            txt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            txt_box.set_hexpand(True)

            title = Gtk.Label()
            title.set_use_markup(True)
            title.set_markup(
                meta["title"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            )
            title.set_halign(Gtk.Align.START)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            title.set_max_width_chars(24)
            title.add_css_class("sidebar-title")

            model_data = next((m for m in self.models if m["model"] == meta["model"]), None)
            is_vlm = bool(model_data and model_data.get("vlm", False))

            model_row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            if is_vlm:
                vlm_ic = Gtk.Image.new_from_icon_name("view-reveal-symbolic")
                vlm_ic.add_css_class("vlm-inline-icon")
                vlm_ic.add_css_class("dim-label")
                model_row_box.append(vlm_ic)

            model = Gtk.Label()
            model.set_use_markup(True)
            model.set_markup(
                meta["model"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            )
            model.set_halign(Gtk.Align.START)
            model.set_ellipsize(Pango.EllipsizeMode.END)
            model.set_max_width_chars(22)
            model.add_css_class("sidebar-subtitle")
            model.add_css_class("dim-label")
            model_row_box.append(model)

            row.title_label = title
            row.model_label = model

            txt_box.append(title)
            txt_box.append(model_row_box)
            main_box.append(txt_box)

            fav_btn = Gtk.Button()
            fav_btn.set_has_frame(False)
            fav_btn.add_css_class("favorite-btn")

            is_fav = (
                self.favourited_chat is not None
                and str(self.favourited_chat) == str(meta["id"])
            )
            if is_fav:
                fav_btn.set_icon_name("starred-symbolic")
                fav_btn.add_css_class("active")
                fav_btn.set_tooltip_text("Unfavourite Chat")
            else:
                fav_btn.set_icon_name("non-starred-symbolic")
                fav_btn.set_tooltip_text("Favourite Chat")

            fav_btn.connect("clicked", self.on_favorite_clicked, meta["id"])
            main_box.append(fav_btn)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic")
            del_btn.add_css_class("delete-btn")
            del_btn.set_has_frame(False)
            del_btn.set_tooltip_text("Delete Chat")
            del_btn.connect("clicked", self.on_delete_clicked, meta["id"])
            main_box.append(del_btn)

            row.set_child(main_box)
            self.history_list.append(row)

            if self.current_session_id is not None and str(meta["id"]) == str(self.current_session_id):
                self.history_list.select_row(row)

    def execute_new_chat(self) -> None:
        self.save_session()
        if hasattr(self, "_search_cache"):
            del self._search_cache

        self.execute_eject()
        self.entry.get_buffer().set_text("")
        display.chat_box_remove_all(self)

        self.history = []
        self.current_session_id = None
        self.is_welcome_screen = False
        self.system_prompt = "You are a helpful assistant."
        self.temperature = 0.7

        self.update_model_ui(refresh_models=False)
        display.add_system_message(self, "Ready. Select a model from the top bar to start.")

        self.history_list.unselect_all()
        if hasattr(self, "nav_list") and self.nav_list:
            self.nav_list.unselect_all()

    def execute_eject(self) -> None:
        if self.server_process:
            proc = self.server_process
            self.server_process = None
            threading.Thread(
                target=flm.stop_server_process, args=(proc,), daemon=True
            ).start()
        self.current_model = None
        self.set_entry_locked(True)
        self.btn_send.set_sensitive(False)
        self.update_model_ui(refresh_models=False)

    def on_favorite_clicked(self, btn, session_id) -> None:
        if self.favourited_chat is not None and str(self.favourited_chat) == str(session_id):
            self.favourited_chat = None
        else:
            self.favourited_chat = str(session_id)
        self.save_config()
        self.update_history_ui()

    def on_delete_clicked(self, btn, session_id):
        handlers.on_delete_clicked(self, btn, session_id)

    def on_delete_response(self, dialog, response, session_id):
        handlers.on_delete_response(self, dialog, response, session_id)

    def on_clear_history(self, action, value):
        handlers.on_clear_history(self, action, value)

    def on_clear_history_response(self, dialog, response):
        handlers.on_clear_history_response(self, dialog, response)

    def on_history_row_activated(self, listbox, row):
        handlers.on_history_row_activated(self, listbox, row)

    def on_switch_dialog_response(self, dialog, response, session_id):
        handlers.on_switch_dialog_response(self, dialog, response, session_id)

    def save_session(self):
        sessions.save_session(self)

    async def load_session(self, session_id) -> None:
        if getattr(self, "_is_loading_session", False):
            return
        self._is_loading_session = True

        try:
            self.is_welcome_screen = False
            if hasattr(self, "nav_list") and self.nav_list:
                self.nav_list.unselect_all()
            self.history = []
            self.current_session_id = session_id
            self.current_model = None
            display.chat_box_remove_all(self)

            self.models = await asyncio.to_thread(flm.get_all_models)
            path = os.path.join(self.history_dir, f"{session_id}.json")

            def read_session_file():
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)

            try:
                data = await asyncio.to_thread(read_session_file)
                if self.current_session_id != session_id:
                    return
                if not isinstance(data, dict):
                    raise ValueError("Invalid session format")

                self.history = data.get("messages", [])
                self.current_model = data.get("model")
                self.system_prompt = data.get("system_prompt", "You are a helpful assistant.")
                self.temperature = data.get("temperature", 0.7)

                for msg in self.history:
                    if not isinstance(msg, dict):
                        continue
                    attachments = msg.get("attachments", [])
                    if not attachments and msg.get("image"):
                        attachments = [{"path": msg.get("image"), "type": "image"}]
                    display.add_message(
                        self, msg.get("content", ""), msg.get("role") == "user", attachments
                    )

                model_data = next(
                    (m for m in self.models if m["model"] == self.current_model), None
                )

                if self.current_model and self.current_model != "none":
                    if model_data and model_data.get("installed", False):
                        display.add_system_message(self, "Resources clearing... please wait.")
                        await asyncio.sleep(1.5)
                        if self.current_session_id != session_id:
                            return
                        self.server_process = flm.start_flm_serve(
                            self.current_model,
                            self.server_process,
                            pmode=self.power_mode,
                            ctx_len=self.context_len,
                        )
                        self.run_task(self.wait_for_server())
                    else:
                        dialog = Adw.AlertDialog.new(
                            "Model Missing",
                            f"The model '{self.current_model}' used in this session is not installed. Would you like to download it?",
                        )
                        dialog.add_response("cancel", "No, keep model unloaded")
                        dialog.add_response("download", "Download")
                        dialog.set_default_response("download")
                        dialog.set_close_response("cancel")
                        dialog.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)
                        dialog.connect("response", self.on_missing_model_response)
                        dialog.present(self.win)

                self.update_model_ui(refresh_models=False)
            except Exception as e:
                display.add_system_message(self, f"Error loading session: {e}")
        finally:
            self._is_loading_session = False

    def on_missing_model_response(self, dialog, response: str) -> None:
        if response == "download":
            model_data = next((m for m in self.models if m["model"] == self.current_model), None)
            if model_data:
                models.confirm_download(self, model_data)
            else:
                display.add_system_message(self, "Error: Model not found in registry.")
        else:
            self.update_model_ui(refresh_models=False)

    def on_new_chat(self, btn) -> None:
        if not self.history:
            self.execute_new_chat()
            return

        dialog = Adw.AlertDialog.new(
            "Start New Chat?",
            "Starting a new chat will clear the current conversation. Continue?",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("new", "Start New Chat")
        dialog.set_default_response("new")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("new", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", self.on_new_chat_response)
        dialog.present(self.win)

    def on_new_chat_response(self, dialog, response: str) -> None:
        if response == "new":
            self.execute_new_chat()

    def on_nav_row_activated(self, listbox, row) -> None:
        if not row:
            return
        if getattr(row, "row_id", None) == "dashboard":
            self.history_list.unselect_all()

            if getattr(self, "is_welcome_screen", False):
                return

            if self.current_session_id is not None:
                self.save_session()

            self.show_welcome_message()

    def show_welcome_message(self) -> None:
        self.is_welcome_screen = True
        self.current_session_id = None
        ui.show_welcome_message(self)

        if hasattr(self, "nav_list") and self.nav_list:
            self.nav_list.select_row(self.nav_list.get_row_at_index(0))

        if getattr(self, "dashboard_timer_id", None) is not None:
            try:
                GLib.source_remove(self.dashboard_timer_id)
            except Exception:
                pass
            self.dashboard_timer_id = None

        self.dashboard_timer_id = GLib.timeout_add_seconds(2, self.update_dashboard_timer)
        self.run_npu_validation_async()

    def update_dashboard_timer(self) -> bool:
        if not getattr(self, "is_welcome_screen", False):
            self.dashboard_timer_id = None
            return False

        try:
            mem = psutil.virtual_memory()
            total_gb = mem.total / (1024 ** 3)
            used_gb = mem.used / (1024 ** 3)
            percent = mem.percent / 100.0

            if hasattr(self, "_ram_card") and self._ram_card:
                self._ram_card._val_lbl.set_text(f"{used_gb:.1f} / {total_gb:.1f}")
                self._ram_card._bar.set_fraction(percent)
                for cls in ("low", "medium", "high"):
                    self._ram_card._bar.remove_css_class(cls)
                self._ram_card._bar.add_css_class(ui._bar_class(percent))
        except Exception as e:
            logging.error(f"Error in dashboard stats timer: {e}")

        return True

    def run_npu_validation_async(self) -> None:
        if hasattr(self, "_npu_card") and self._npu_card:
            self._npu_card._val_lbl.set_text("Validating")
            self._npu_card._bar.set_fraction(0.0)

        if hasattr(self, "diagnostic_banner") and self.diagnostic_banner:
            self.diagnostic_banner.set_visible(False)

        def run():
            try:
                res = subprocess.run(
                    ["flm", "validate"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    env=flm._c_locale_env(),
                )
                success = res.returncode == 0
                stdout = res.stdout.strip()
                stderr = res.stderr.strip()
                output = stdout or stderr or "Validation executed successfully."
            except Exception as e:
                success = False
                output = f"Could not execute flm validate: {e}"

            npu_details = ui.get_npu_details()
            GLib.idle_add(self._on_npu_validation_done, success, output, npu_details)

        threading.Thread(target=run, daemon=True).start()

    def _on_npu_validation_done(self, success: bool, output: str, npu_details: dict) -> bool:
        if not getattr(self, "is_welcome_screen", False):
            return False

        if hasattr(self, "_npu_card") and self._npu_card:
            if npu_details.get("present", False):
                if hasattr(self._npu_card, "_name_lbl") and self._npu_card._name_lbl:
                    self._npu_card._name_lbl.set_text(npu_details["name"])
                if hasattr(self._npu_card, "_lim_lbl") and self._npu_card._lim_lbl:
                    fw_version = npu_details["firmware"]
                    self._npu_card._lim_lbl.set_label(
                        f"v{fw_version}" if fw_version != "Unknown" else "flm"
                    )

            for cls in ("low", "medium", "high"):
                self._npu_card._bar.remove_css_class(cls)

            if success:
                ctx_status = npu_details.get("contexts", "Validated")
                self._npu_card._val_lbl.set_text("Active" if "Active" in ctx_status else "Validated")
                self._npu_card._bar.set_fraction(1.0)
                self._npu_card._bar.add_css_class("low")
                if hasattr(self._npu_card, "_unit_lbl") and self._npu_card._unit_lbl:
                    self._npu_card._unit_lbl.set_text(npu_details.get("columns", "NPU"))
            else:
                self._npu_card._val_lbl.set_text("FAILED")
                self._npu_card._bar.set_fraction(0.2)
                self._npu_card._bar.add_css_class("high")
                if hasattr(self._npu_card, "_unit_lbl") and self._npu_card._unit_lbl:
                    self._npu_card._unit_lbl.set_text("ERROR")

        if hasattr(self, "diagnostic_banner") and self.diagnostic_banner:
            memlock_warning = False
            memlock_soft_str = "Unlimited"
            try:
                soft_lim, _hard_lim = resource.getrlimit(resource.RLIMIT_MEMLOCK)
                if soft_lim != resource.RLIM_INFINITY and soft_lim != -1:
                    if soft_lim < 16 * 1024 * 1024 * 1024:
                        memlock_warning = True
                        memlock_soft_str = f"{soft_lim / (1024 * 1024 * 1024):.1f} GB"
            except Exception:
                pass

            lines = [line.strip() for line in output.splitlines() if line.strip()]
            title = "NPU Memory Validation Succeeded" if success else "NPU Memory Validation Failed"
            subtitle = output

            if success:
                if memlock_warning:
                    title = "NPU Alert: Low Memory Lock Limit (memlock)"
                    subtitle = (
                        f"Current limit is {memlock_soft_str}. Although validation succeeded, "
                        "unlimited memory locking is required to lock LLM weights."
                    )
                    if hasattr(self, "diagnostic_fix_btn"):
                        self.diagnostic_fix_btn.set_visible(True)
                else:
                    active_str = (
                        f"NPU active contexts: {npu_details['contexts']}. "
                        if npu_details.get("present", False)
                        else ""
                    )
                    title = "NPU Memory Validation Passed"
                    subtitle = (
                        f"Validated NPU reserved memory on {npu_details['name']}.\n"
                        f"{active_str}Columns: {npu_details['columns']} | Firmware: {npu_details['firmware']}"
                    )
                    if hasattr(self, "diagnostic_fix_btn"):
                        self.diagnostic_fix_btn.set_visible(False)
            else:
                if memlock_warning:
                    title = "NPU Error: Low memlock Limit Detected"
                    subtitle = (
                        f"NPU validation failed. Locked memory limit ({memlock_soft_str}) "
                        "is too low to reserve NPU memory."
                    )
                    if hasattr(self, "diagnostic_fix_btn"):
                        self.diagnostic_fix_btn.set_visible(True)
                else:
                    if lines:
                        title = f"NPU Error: {lines[0]}"
                        subtitle = (
                            "\n".join(lines[1:])
                            if len(lines) > 1
                            else "Run 'flm validate' in terminal for more details."
                        )
                    if hasattr(self, "diagnostic_fix_btn"):
                        self.diagnostic_fix_btn.set_visible(False)

            self.diagnostic_title.set_text(title)
            self.diagnostic_subtitle.set_text(subtitle)

            self.diagnostic_banner.remove_css_class("success")
            self.diagnostic_banner.remove_css_class("warning")
            self.diagnostic_banner.remove_css_class("error")

            if success:
                self.diagnostic_banner.add_css_class("warning" if memlock_warning else "success")
            else:
                self.diagnostic_banner.add_css_class("error")

            self.diagnostic_banner.set_visible(True)

        return False

    def on_apply_fixes_clicked(self, btn) -> None:
        dialog = Adw.AlertDialog.new(
            "Apply Memlock Fix?",
            "This will configure your system limits to allow unlimited memory locking for the NPU. You will be prompted for your password.\n\nA reboot (or logging out and back in) is required after applying.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("apply", "Apply Fix")
        dialog.set_default_response("apply")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", self._on_apply_fixes_response)
        dialog.present(self.win)

    def _on_apply_fixes_response(self, dialog, response: str) -> None:
        if response == "apply":
            self.run_task(self._apply_memlock_fix_async())

    async def _apply_memlock_fix_async(self) -> None:
        conf_file = "/etc/security/limits.d/99-fastflowlm-gtk.conf"
        cmd = f"mkdir -p /etc/security/limits.d && echo '* - memlock unlimited' > {conf_file} && chmod 644 {conf_file}"

        try:
            proc = await asyncio.create_subprocess_exec(
                "pkexec", "sh", "-c", cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            _stdout, stderr = await proc.communicate()

            if proc.returncode == 0:
                dialog = Adw.AlertDialog.new(
                    "Configuration Applied",
                    "System memory limits have been updated.\n\nYou need to restart your computer (or log out and back in) for the changes to take effect.",
                )
                dialog.add_response("later", "Reboot Later")
                dialog.add_response("reboot", "Reboot Now")
                dialog.set_default_response("later")
                dialog.set_close_response("later")
                dialog.set_response_appearance("reboot", Adw.ResponseAppearance.SUGGESTED)

                def on_reboot_response(_d, r):
                    if r == "reboot":
                        subprocess.Popen(["systemctl", "reboot"])

                dialog.connect("response", on_reboot_response)
                dialog.present(self.win)
                if hasattr(self, "diagnostic_fix_btn"):
                    self.diagnostic_fix_btn.set_visible(False)
            else:
                err_msg = stderr.decode(errors="replace").strip() if stderr else "Authentication failed or cancelled."
                display.add_system_message(self, f"Failed to apply fix: {err_msg}")
        except Exception as e:
            display.add_system_message(self, f"Error running fix: {e}")

    def on_key_pressed(self, ctrl, keyval, keycode, state):
        return handlers.on_key_pressed(self, ctrl, keyval, keycode, state)

    def on_send(self, widget):
        handlers.on_send(self, widget)

    async def _on_send_async(self, text: str, attachments: list) -> None:
        text_blocks = []
        attachments_for_history = []

        ext_map = {
            ".py": "python", ".cpp": "cpp", ".c": "c", ".h": "cpp",
            ".sh": "bash", ".js": "javascript", ".ts": "typescript",
            ".json": "json", ".md": "markdown", ".html": "html",
            ".css": "css", ".txt": "text",
        }

        def read_files():
            max_file_bytes = 100 * 1024
            for att in attachments:
                if att["type"] == "text":
                    try:
                        with open(att["path"], "r", encoding="utf-8", errors="replace") as f:
                            content = f.read(max_file_bytes + 1)
                        truncated = len(content) > max_file_bytes
                        if truncated:
                            content = content[:max_file_bytes]
                        _, ext = os.path.splitext(att["path"].lower())
                        lang = ext_map.get(ext, "")
                        truncation_note = "\n\n[File truncated at 100 KB]" if truncated else ""
                        text_blocks.append(
                            f"\n\n### File: {att['name']}\n```{lang}\n{content}\n```{truncation_note}"
                        )
                    except Exception as e:
                        logging.error(f"Failed to read file {att['path']}: {e}")
                        text_blocks.append(f"\n\n### File: {att['name']}\n(Error reading file: {e})")
                else:
                    attachments_for_history.append(att)

        await asyncio.to_thread(read_files)

        full_prompt = text
        if text_blocks:
            if full_prompt:
                full_prompt += "\n" + "\n".join(text_blocks)
            else:
                full_prompt = "Attached files:\n" + "\n".join(text_blocks)

        display.add_message(self, full_prompt, is_user=True, attachments=attachments_for_history)
        self.history.append({
            "role": "user",
            "content": full_prompt,
            "attachments": attachments_for_history,
        })
        self.save_session()
        self.update_model_ui(refresh_models=False)
        display.scroll_to_bottom(self)

        self.ai_task = self.run_task(self.get_ai_response())

    def set_entry_locked(self, locked: bool, message: str = "Please wait...") -> None:
        self.entry.set_sensitive(not locked)
        self.entry.set_editable(not locked)

        buffer = self.entry.get_buffer()
        if locked:
            buffer.set_text(message)
            self.entry.set_justification(Gtk.Justification.CENTER)
            self.entry.add_css_class("locked-entry")
        else:
            buffer.set_text("")
            self.entry.set_justification(Gtk.Justification.LEFT)
            self.entry.remove_css_class("locked-entry")

    def unlock_ui(self) -> bool:
        self.is_sending = False
        if getattr(self, "is_welcome_screen", False):
            self.btn_send.set_icon_name("mail-send-symbolic")
            self.set_entry_locked(True, "Start a new chat to begin")
            self.btn_send.set_sensitive(False)
            self.btn_attach.set_sensitive(False)
            self.update_shortcuts_sensitivity()
            return False

        self.input_box.set_sensitive(True)
        self.input_scroll.set_sensitive(True)
        self.set_entry_locked(False)
        self.btn_attach.set_sensitive(self.is_current_model_ready_for_attach())
        self.btn_send.set_icon_name("mail-send-symbolic")
        self.btn_send.set_tooltip_text("Send message")
        self.update_shortcuts_sensitivity()
        self.entry.grab_focus()
        return False

    async def get_ai_response(self) -> None:
        if not self.current_model or self.current_model == "none":
            display.add_system_message(self, "Please select a model first.")
            self.unlock_ui()
            return

        model_data = next((m for m in self.models if m["model"] == self.current_model), None)
        if model_data and not model_data.get("installed", False):
            display.add_system_message(
                self, f"Error: {self.current_model} is not downloaded. Please download it first."
            )
            self.unlock_ui()
            return

        if not flm.is_server_ready(self.current_model, server_process=self.server_process):
            display.add_system_message(
                self, "Error: Model server is not responding. Try reloading the model."
            )
            self.unlock_ui()
            return

        thinking_box = display.add_spinner(self)
        bubble = display.add_message(self, "", is_user=False)
        full_content = ""
        stream = None
        data_stream = None

        try:
            def _encode_image_to_b64(img_path: str):
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file(img_path)
                    if pixbuf is None:
                        return None
                    max_dim = 1024
                    w, h = pixbuf.get_width(), pixbuf.get_height()
                    if w > max_dim or h > max_dim:
                        scale = min(max_dim / w, max_dim / h)
                        pixbuf = pixbuf.scale_simple(
                            max(1, int(w * scale)),
                            max(1, int(h * scale)),
                            GdkPixbuf.InterpType.BILINEAR,
                        )
                    if pixbuf.get_has_alpha():
                        white = GdkPixbuf.Pixbuf.new(
                            GdkPixbuf.Colorspace.RGB,
                            False,
                            8,
                            pixbuf.get_width(),
                            pixbuf.get_height(),
                        )
                        white.fill(0xFFFFFFFF)
                        pixbuf.composite(
                            white,
                            0,
                            0,
                            pixbuf.get_width(),
                            pixbuf.get_height(),
                            0,
                            0,
                            1,
                            1,
                            GdkPixbuf.InterpType.BILINEAR,
                            255,
                        )
                        pixbuf = white
                    ok, buf = pixbuf.save_to_bufferv("jpeg", ["quality"], ["90"])
                    if ok:
                        return base64.b64encode(buf).decode("utf-8")
                    logging.error(f"Failed JPEG encode: {img_path}")
                    return None
                except Exception as e:
                    logging.error(f"Image encode error {img_path}: {e}")
                    return None

            def _build_messages_sync():
                # Always use multipart list content for VLM server compatibility
                built = []
                if hasattr(self, "system_prompt") and self.system_prompt:
                    built.append({
                        "role": "system",
                        "content": [{"type": "text", "text": self.system_prompt}],
                    })

                for msg in self.history:
                    role = msg["role"]
                    text_content = msg.get("content", "")

                    img_paths = []
                    if msg.get("image"):
                        p = msg["image"]
                        if p and os.path.exists(p):
                            img_paths.append(p)
                    for att in msg.get("attachments", []):
                        if isinstance(att, dict) and att.get("type") == "image":
                            p = att.get("path")
                            if p and p not in img_paths and os.path.exists(p):
                                img_paths.append(p)

                    content_parts = [{"type": "text", "text": text_content}]
                    for img_path in img_paths:
                        encoded = _encode_image_to_b64(img_path)
                        if encoded:
                            content_parts.append({
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                            })

                    if built and built[-1]["role"] == role:
                        prev_parts = built[-1]["content"]
                        merged_text = False
                        for item in prev_parts:
                            if item.get("type") == "text":
                                item["text"] += "\n" + text_content
                                merged_text = True
                                break
                        if not merged_text:
                            prev_parts.append({"type": "text", "text": text_content})
                        for part in content_parts[1:]:
                            prev_parts.append(part)
                    else:
                        built.append({"role": role, "content": content_parts})

                return built

            messages = await asyncio.to_thread(_build_messages_sync)

            try:
                payload_bytes = len(json.dumps(messages).encode("utf-8"))
                if payload_bytes > 25 * 1024 * 1024:
                    display.add_system_message(
                        self,
                        f"Error: Files and chat history are too large ({payload_bytes / 1024 / 1024:.1f} MB).\n"
                        "Please start a new chat or use smaller/fewer images.",
                    )
                    return
            except Exception:
                pass

            try:
                stream = await network.get_ai_response(self, bubble, thinking_box, messages)
            except RuntimeError as e:
                display.add_system_message(self, f"Error: {e}")
                return

            if not stream:
                display.add_system_message(
                    self, "Error: Connection lost or local server failed to respond."
                )
                return

            data_stream = Gio.DataInputStream.new(stream)
            while True:
                line_bytes_result = await utils.gio_async(
                    data_stream, "read_line_async", GLib.PRIORITY_DEFAULT, None
                )
                if line_bytes_result is None:
                    break

                line_bytes, _length = line_bytes_result
                if line_bytes is None:
                    break
                line = line_bytes.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if line.startswith("data: "):
                    content = line[6:]
                    if content == "[DONE]":
                        break
                    try:
                        chunk = json.loads(content)
                        if "choices" in chunk and len(chunk["choices"]) > 0:
                            text = chunk["choices"][0].get("delta", {}).get("content")
                            if text:
                                if thinking_box and thinking_box.get_parent() == self.chat_box:
                                    self.chat_box.remove(thinking_box)
                                    thinking_box = None
                                full_content += text
                                if bubble is not None:
                                    markup = utils.markdown_to_pango(full_content)
                                    try:
                                        Pango.parse_markup(markup, -1, "\x00")
                                        bubble.set_use_markup(True)
                                        bubble.set_markup(markup)
                                    except GLib.Error as e:
                                        logging.debug(f"Invalid pango markup in stream: {e}")
                                        bubble.set_use_markup(False)
                                        bubble.set_text(full_content)
                                display.scroll_to_bottom(self)
                    except json.JSONDecodeError as e:
                        logging.error(f"JSON parsing error: {e}")

            def finish_message_ui():
                parent = bubble.get_parent() if bubble else None
                if parent:
                    parent.remove(bubble)
                    display.render_message_chunks(self, parent, full_content)

                    if full_content:
                        header = parent.get_first_child()
                        if header:
                            copy_btn = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
                            copy_btn.add_css_class("flat")
                            copy_btn.add_css_class("bubble-action-btn")
                            copy_btn.set_tooltip_text("Copy Response")
                            copy_btn.connect(
                                "clicked", lambda _b: display.copy_to_clipboard(full_content, self)
                            )
                            header.append(copy_btn)

                if full_content:
                    self.history.append({"role": "assistant", "content": full_content})
                    self.save_session()

            finish_message_ui()

        except asyncio.CancelledError:
            if full_content:
                parent = bubble.get_parent() if bubble else None
                if parent:
                    parent.remove(bubble)
                    display.render_message_chunks(self, parent, full_content)
                    header = parent.get_first_child()
                    if header:
                        copy_btn = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
                        copy_btn.add_css_class("flat")
                        copy_btn.add_css_class("bubble-action-btn")
                        copy_btn.set_tooltip_text("Copy Response")
                        copy_btn.connect(
                            "clicked", lambda _b: display.copy_to_clipboard(full_content, self)
                        )
                        header.append(copy_btn)

                self.history.append({"role": "assistant", "content": full_content})
                self.save_session()
            raise
        except Exception as e:
            logging.error(f"General response error: {e}")
        finally:
            if data_stream:
                try:
                    data_stream.close_async(GLib.PRIORITY_DEFAULT, None, None, None)
                except Exception:
                    pass
            elif stream:
                try:
                    stream.close_async(GLib.PRIORITY_DEFAULT, None, None, None)
                except Exception:
                    pass

            self.unlock_ui()
            if thinking_box and thinking_box.get_parent() == self.chat_box:
                self.chat_box.remove(thinking_box)
            if not full_content and bubble is not None:
                try:
                    p1 = bubble.get_parent()
                    if p1:
                        p2 = p1.get_parent()
                        if p2 and p2.get_parent() == self.chat_box:
                            self.chat_box.remove(p2)
                except Exception as e:
                    logging.error(f"Error cleaning up empty bubble: {e}")

    def on_theme_color_changed(self, action, state) -> None:
        action.set_state(state)
        color_name = state.get_string()
        self.theme_name = color_name
        theme.apply_theme(self, color_name)
        self.save_config()

    def on_search_chats_activated(self, action, param) -> None:
        if not self.btn_sidebar.get_active():
            self.btn_sidebar.set_active(True)
        self.search_entry.grab_focus()

    def on_copy_last_activated(self, action, param) -> None:
        for msg in reversed(self.history):
            if msg.get("role") == "assistant" and msg.get("content"):
                display.copy_to_clipboard(msg["content"], self)
                return

    def on_show_shortcuts_activated(self, action, param) -> None:
        if hasattr(Adw, "ShortcutsDialog"):
            dialog = Adw.ShortcutsDialog()

            nav_section = Adw.ShortcutsSection(title="Navigation")
            nav_section.add(Adw.ShortcutsItem.new("Toggle Sidebar", "F9"))
            nav_section.add(Adw.ShortcutsItem.new("Search Chats", "<Ctrl>f"))
            dialog.add(nav_section)

            chat_section = Adw.ShortcutsSection(title="Chat Actions")
            chat_section.add(Adw.ShortcutsItem.new("Start New Chat", "<Ctrl>n"))
            chat_section.add(Adw.ShortcutsItem.new("Send Message", "Return"))
            chat_section.add(Adw.ShortcutsItem.new("Insert Newline", "<Shift>Return"))
            chat_section.add(Adw.ShortcutsItem.new("Copy Last Response", "<Ctrl><Shift>c"))
            dialog.add(chat_section)

            app_section = Adw.ShortcutsSection(title="Application")
            app_section.add(Adw.ShortcutsItem.new("Keyboard Shortcuts", "<Ctrl>question"))
            dialog.add(app_section)

            dialog.present(self.win)
            return

        shortcuts_win = Gtk.ShortcutsWindow(transient_for=self.win)
        nav_group = Gtk.ShortcutsGroup(title="Navigation")
        nav_group.append(Gtk.ShortcutsShortcut(title="Toggle Sidebar", accelerator="F9"))
        nav_group.append(Gtk.ShortcutsShortcut(title="Search Chats", accelerator="<Ctrl>f"))
        chat_group = Gtk.ShortcutsGroup(title="Chat Actions")
        chat_group.append(Gtk.ShortcutsShortcut(title="Start New Chat", accelerator="<Ctrl>n"))
        chat_group.append(Gtk.ShortcutsShortcut(title="Send Message", accelerator="Return"))
        chat_group.append(Gtk.ShortcutsShortcut(title="Insert Newline", accelerator="<Shift>Return"))
        chat_group.append(Gtk.ShortcutsShortcut(title="Copy Last Response", accelerator="<Ctrl><Shift>c"))
        app_group = Gtk.ShortcutsGroup(title="Application")
        app_group.append(Gtk.ShortcutsShortcut(title="Keyboard Shortcuts", accelerator="<Ctrl>question"))
        section = Gtk.ShortcutsSection(title="General", section_name="general")
        section.append(nav_group)
        section.append(chat_group)
        section.append(app_group)
        shortcuts_win.add_section(section)
        shortcuts_win.present()

    def on_about_activated(self, action, param) -> None:
        about = Adw.AboutDialog()
        about.set_application_name(APP_NAME)
        about.set_application_icon(APP_ID)
        about.set_version(APP_VER)
        about.set_developer_name("Marley")
        about.set_website(REPO_URL)
        about.set_issue_url(ISSUE_URL)
        about.set_license_type(Gtk.License.MIT_X11)
        about.set_comments(
            "A clean GTK4 and Libadwaita desktop chat app for FastFlowLM."
        )
        about.set_developers(["Marley <warburtonmarley@proton.me>"])
        about.present(self.win)

    def update_shortcuts_sensitivity(self) -> None:
        if not hasattr(self, "action_new_chat"):
            return
        is_locked = len(self.downloading_models) > 0 or self.is_sending
        has_history = len(self.history) > 0

        self.action_new_chat.set_enabled(not is_locked)
        self.action_search_chats.set_enabled(not is_locked)
        self.action_copy_last.set_enabled(not is_locked and has_history)

    def do_shutdown(self) -> None:
        if self.dashboard_timer_id is not None:
            try:
                GLib.source_remove(self.dashboard_timer_id)
            except Exception:
                pass
            self.dashboard_timer_id = None

        self.save_session()

        for task in list(self.tasks):
            if not task.done():
                task.cancel()

        if self.download_process is not None and self.download_process.returncode is None:
            try:
                self.download_process.terminate()
            except Exception:
                pass
            self.download_process = None

        if self.server_process is not None:
            flm.stop_server_process(self.server_process)
            self.server_process = None

        Adw.Application.do_shutdown(self)
