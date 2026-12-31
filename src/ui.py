# UI builders for sidebar, main chat view, NPU dashboard, memlock gate, and settings popover
import asyncio
import logging
import os
import platform
import shutil
import subprocess

import psutil
from gi.repository import Adw, Gdk, GObject, Gtk, Pango

import display
import flm

PMODE_OPTIONS = [
    ("powersaver", "Power Saver"),
    ("balanced", "Balanced"),
    ("performance", "Performance"),
    ("turbo", "Turbo"),
]

CTX_OPTIONS = [
    ("1024", "1024 Tokens"),
    ("2048", "2048 Tokens"),
    ("4096", "4096 Tokens"),
    ("8192", "8192 Tokens"),
    ("16384", "16k Tokens"),
    ("32768", "32k Tokens"),
]


def _bar_class(fraction: float) -> str:
    if fraction < 0.5:
        return "low"
    if fraction < 0.8:
        return "medium"
    return "high"


def _get_new_chat_icon() -> str:
    display_default = Gdk.Display.get_default()
    if display_default:
        icon_theme = Gtk.IconTheme.get_for_display(display_default)
        if icon_theme.has_icon("tab-new-symbolic"):
            return "tab-new-symbolic"
    return "document-new-symbolic"


def get_cpu_name() -> str:
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8") as f:
            for line in f:
                if "model name" in line:
                    name = line.split(":", 1)[1].strip()
                    if " w/" in name:
                        name = name.split(" w/", 1)[0]
                    if " with " in name:
                        name = name.split(" with ", 1)[0]
                    name = name.replace("Processor", "").strip()
                    return name
    except Exception:
        pass
    return platform.processor() or "AMD Ryzen AI"


def get_npu_details() -> dict:
    details = {
        "present": False,
        "name": "AMD NPU",
        "firmware": "Unknown",
        "contexts": "No active contexts",
        "columns": "8 Columns",
    }
    if not shutil.which("xrt-smi"):
        return details

    env = flm._c_locale_env()
    try:
        res = subprocess.run(
            ["xrt-smi", "examine"],
            capture_output=True,
            text=True,
            timeout=3,
            env=env,
        )
        if res.returncode == 0:
            details["present"] = True
            for line in res.stdout.splitlines():
                if "NPU Firmware Version" in line:
                    details["firmware"] = line.split(":", 1)[1].strip()
                elif "RyzenAI" in line or "npu" in line.lower():
                    parts = [p.strip() for p in line.split("|") if p.strip()]
                    if len(parts) >= 2 and "BDF" not in parts[0]:
                        details["name"] = parts[1]

        res_device = subprocess.run(
            ["xrt-smi", "examine", "-r", "all"],
            capture_output=True,
            text=True,
            timeout=3,
            env=env,
        )
        if res_device.returncode == 0:
            stdout = res_device.stdout
            if "No hardware contexts running" in stdout:
                details["contexts"] = "Idle (0 Contexts)"
            elif "AIE Partitions" in stdout:
                details["contexts"] = "Active Contexts"

            for line in stdout.splitlines():
                if "Total Columns" in line:
                    details["columns"] = line.split(":", 1)[1].strip() + " Columns"
    except Exception as e:
        logging.error(f"Error parsing NPU details: {e}")

    return details


def _build_monitor_card(
    icon_name: str, name: str, val_str: str, unit_str: str, fraction: float = 0.0
) -> Gtk.Box:
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    card.add_css_class("monitor-card")
    card.set_hexpand(True)

    top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    top_row.set_hexpand(True)

    icon = Gtk.Image.new_from_icon_name(icon_name)
    icon.add_css_class("monitor-icon")
    top_row.append(icon)

    name_lbl = Gtk.Label(label=name)
    name_lbl.add_css_class("monitor-name-label")
    name_lbl.set_halign(Gtk.Align.START)
    name_lbl.set_hexpand(True)
    name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    top_row.append(name_lbl)

    card.append(top_row)

    val_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    val_row.set_halign(Gtk.Align.START)
    val_row.set_margin_top(8)

    val_lbl = Gtk.Label(label=val_str)
    val_lbl.add_css_class("monitor-value-label")
    val_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    val_lbl.set_halign(Gtk.Align.START)
    val_row.append(val_lbl)

    unit_lbl = Gtk.Label(label=unit_str)
    unit_lbl.add_css_class("monitor-unit-label")
    unit_lbl.set_valign(Gtk.Align.END)
    unit_lbl.set_margin_bottom(3)
    val_row.append(unit_lbl)
    card.append(val_row)

    bar = Gtk.ProgressBar()
    bar.add_css_class("usage-bar")
    bar.set_fraction(fraction)
    card.append(bar)

    card._val_lbl = val_lbl
    card._bar = bar
    card._name_lbl = name_lbl
    card._unit_lbl = unit_lbl
    card._top_row = top_row

    return card


def show_welcome_message(app) -> None:
    display.chat_box_remove_all(app)

    app.model_btn.set_sensitive(False)
    app.model_btn.set_popover(None)
    app.model_btn.set_tooltip_text("Start a new chat to select a model.")

    app.set_entry_locked(True, "Start a new chat to begin")
    app.btn_send.set_sensitive(False)
    app.btn_repair.set_sensitive(False)
    app.btn_attach.set_sensitive(False)

    welcome_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    welcome_container.set_hexpand(True)
    welcome_container.set_halign(Gtk.Align.FILL)

    # Hero banner matching arch-gtk CenterBox layout
    hero_box = Gtk.CenterBox()
    hero_box.add_css_class("hero-box")

    status_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    status_box.set_valign(Gtk.Align.CENTER)
    status_pill = Gtk.Label(label="● Live")
    status_pill.add_css_class("live-status-pill")
    status_box.append(status_pill)
    hero_box.set_start_widget(status_box)

    center_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    center_content.set_halign(Gtk.Align.CENTER)
    center_content.set_valign(Gtk.Align.CENTER)

    hero_icon = Gtk.Image.new_from_icon_name("computer-symbolic")
    hero_icon.set_pixel_size(48)
    hero_icon.add_css_class("hero-icon")
    center_content.append(hero_icon)

    text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    text_box.set_valign(Gtk.Align.CENTER)

    title_lbl = Gtk.Label(label="FastFlowLM Dashboard")
    title_lbl.add_css_class("hero-title")
    title_lbl.set_halign(Gtk.Align.START)
    title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    text_box.append(title_lbl)

    subtitle_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    subtitle_lbl = Gtk.Label(label="Local LLM workspace on")
    subtitle_lbl.add_css_class("hero-subtitle")
    subtitle_box.append(subtitle_lbl)

    cpu_badge = Gtk.Label(label=get_cpu_name())
    cpu_badge.add_css_class("hero-cpu-badge")
    cpu_badge.set_ellipsize(Pango.EllipsizeMode.END)
    cpu_badge.set_max_width_chars(30)
    subtitle_box.append(cpu_badge)
    text_box.append(subtitle_box)

    center_content.append(text_box)
    hero_box.set_center_widget(center_content)

    welcome_container.append(hero_box)

    # Diagnostic banner
    diag_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    diag_box.add_css_class("diagnostic-row")
    diag_box.add_css_class("warning")
    diag_box.set_visible(False)

    diag_title = Gtk.Label()
    diag_title.add_css_class("diagnostic-row-title")
    diag_title.set_halign(Gtk.Align.START)
    diag_title.set_wrap(True)
    diag_box.append(diag_title)

    diag_sub = Gtk.Label()
    diag_sub.add_css_class("diagnostic-row-subtitle")
    diag_sub.set_halign(Gtk.Align.START)
    diag_sub.set_wrap(True)
    diag_box.append(diag_sub)

    diag_fix_btn = Gtk.Button(label="Apply Memlock Fix")
    diag_fix_btn.add_css_class("suggested-action")
    diag_fix_btn.add_css_class("pill")
    diag_fix_btn.set_halign(Gtk.Align.START)
    diag_fix_btn.set_margin_top(8)
    diag_fix_btn.set_visible(False)
    if hasattr(app, "on_apply_fixes_clicked"):
        diag_fix_btn.connect("clicked", app.on_apply_fixes_clicked)
    diag_box.append(diag_fix_btn)

    app.diagnostic_banner = diag_box
    app.diagnostic_title = diag_title
    app.diagnostic_subtitle = diag_sub
    app.diagnostic_fix_btn = diag_fix_btn
    welcome_container.append(diag_box)

    # Main 2 column dashboard grid
    main_grid = Gtk.Grid()
    main_grid.set_column_homogeneous(True)
    main_grid.set_column_spacing(16)
    main_grid.set_row_spacing(16)

    # Left column: hardware & NPU resources
    res_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

    sec_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    sec_header.add_css_class("section-title-box")
    sec_icon = Gtk.Image.new_from_icon_name("drive-harddisk-symbolic")
    sec_icon.add_css_class("category-icon")
    sec_header.append(sec_icon)
    sec_lbl = Gtk.Label(label="NPU & System Resources")
    sec_lbl.add_css_class("section-title-label")
    sec_header.append(sec_lbl)
    res_box.append(sec_header)

    cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

    mem = psutil.virtual_memory()
    total_gb = mem.total / (1024 ** 3)
    used_gb = mem.used / (1024 ** 3)
    percent = mem.percent / 100.0

    ram_card = _build_monitor_card(
        "drive-harddisk-symbolic",
        "System RAM",
        f"{used_gb:.1f} / {total_gb:.1f}",
        "GB",
        percent,
    )
    ram_card._bar.add_css_class(_bar_class(percent))

    lim_lbl = Gtk.Label(label=f"{total_gb:.0f}GB Max")
    lim_lbl.add_css_class("monitor-limit-badge")
    lim_lbl.set_halign(Gtk.Align.END)
    ram_card._top_row.append(lim_lbl)

    cards_box.append(ram_card)

    npu_card = _build_monitor_card(
        "applications-science-symbolic",
        "AMD NPU",
        "Validating",
        "NPU",
        0.0,
    )
    npu_card._bar.add_css_class("low")

    npu_lim_lbl = Gtk.Label(label="checking")
    npu_lim_lbl.add_css_class("monitor-limit-badge")
    npu_lim_lbl.set_halign(Gtk.Align.END)
    npu_card._top_row.append(npu_lim_lbl)
    npu_card._lim_lbl = npu_lim_lbl

    cards_box.append(npu_card)
    res_box.append(cards_box)

    app._dashboard_cards = [ram_card, npu_card]
    app._ram_card = ram_card
    app._npu_card = npu_card

    main_grid.attach(res_box, 0, 0, 1, 1)

    # Right column: welcome & quick start
    welcome_info_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    welcome_info_card.add_css_class("monitor-card")
    welcome_info_card.set_vexpand(True)
    welcome_info_card.set_hexpand(True)

    welcome_title_lbl = Gtk.Label(label="Welcome to FastFlowLM")
    welcome_title_lbl.add_css_class("section-title-label")
    welcome_title_lbl.set_halign(Gtk.Align.START)
    welcome_info_card.append(welcome_title_lbl)

    info_desc = Gtk.Label()
    info_desc.set_markup(
        "<span size='medium'>Native GTK4 chat interface for local models on FastFlowLM.</span>\n\n"
        "• Download, switch, and manage local models inside the app\n"
        "• Drag and drop images (for vision models) and text or code files\n"
        "• Syntax highlighted code blocks with quick copy buttons\n"
        "• Searchable chat history with pinned favourites and Markdown export\n"
        "• Live RAM and AMD NPU status checks"
    )
    info_desc.set_halign(Gtk.Align.START)
    info_desc.set_xalign(0.0)
    info_desc.set_wrap(True)
    welcome_info_card.append(info_desc)

    action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    action_box.set_margin_top(12)
    action_box.set_halign(Gtk.Align.CENTER)

    btn_start = Gtk.Button(label="Start New Chat")
    btn_start.add_css_class("pill")
    btn_start.add_css_class("accent-btn")
    btn_start.set_halign(Gtk.Align.CENTER)
    btn_start.set_size_request(200, -1)
    btn_start.connect("clicked", lambda _b: app.on_new_chat(None))
    action_box.append(btn_start)

    credits_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    credits_box.set_halign(Gtk.Align.CENTER)
    credits_box.set_margin_top(8)

    link_ui = Gtk.LinkButton(
        uri="https://github.com/marleylinux/FastFlowLM-gtk", label="FastFlowLM-gtk"
    )
    link_ui.set_halign(Gtk.Align.CENTER)
    credits_box.append(link_ui)

    link_engine = Gtk.LinkButton(
        uri="https://github.com/FastFlowLM/FastFlowLM", label="Powered by FastFlowLM"
    )
    link_engine.add_css_class("dim-label")
    link_engine.set_halign(Gtk.Align.CENTER)
    credits_box.append(link_engine)

    action_box.append(credits_box)
    welcome_info_card.append(action_box)

    main_grid.attach(welcome_info_card, 1, 0, 1, 1)

    welcome_container.append(main_grid)
    app.chat_box.append(welcome_container)


def build_sidebar(app) -> Adw.ToolbarView:
    toolbar_view = Adw.ToolbarView()
    toolbar_view.add_css_class("sidebar-pane")

    sidebar_header = Adw.HeaderBar()
    sidebar_header.add_css_class("sidebar-header")
    sidebar_header.set_show_end_title_buttons(False)

    app.btn_new = Gtk.Button(icon_name=_get_new_chat_icon())
    app.btn_new.set_tooltip_text("New Chat (Ctrl+N)")
    app.btn_new.connect("clicked", app.on_new_chat)
    sidebar_header.pack_start(app.btn_new)

    app.options_btn = Gtk.MenuButton(icon_name="open-menu-symbolic")
    app.options_btn.set_tooltip_text("Main Menu")
    sidebar_header.pack_end(app.options_btn)

    toolbar_view.add_top_bar(sidebar_header)

    content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    app.nav_list = Gtk.ListBox()
    app.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    app.nav_list.add_css_class("navigation-sidebar")
    app.nav_list.connect("row-activated", app.on_nav_row_activated)

    db_row = Gtk.ListBoxRow()
    db_row.row_id = "dashboard"

    db_main_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    db_main_box.set_margin_start(6)
    db_main_box.set_margin_end(4)
    db_main_box.set_margin_top(4)
    db_main_box.set_margin_bottom(4)

    db_icon = Gtk.Image.new_from_icon_name("view-grid-symbolic")
    db_icon.set_pixel_size(20)
    db_icon.set_valign(Gtk.Align.CENTER)
    db_icon.set_halign(Gtk.Align.CENTER)
    db_icon.set_margin_end(4)

    db_txt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    db_txt_box.set_hexpand(True)

    db_title = Gtk.Label(label="Dashboard")
    db_title.set_halign(Gtk.Align.START)
    db_title.set_ellipsize(Pango.EllipsizeMode.END)
    db_title.add_css_class("sidebar-title")

    db_sub = Gtk.Label(label="NPU, RAM & System Stats")
    db_sub.set_halign(Gtk.Align.START)
    db_sub.set_ellipsize(Pango.EllipsizeMode.END)
    db_sub.add_css_class("sidebar-subtitle")
    db_sub.add_css_class("dim-label")

    db_txt_box.append(db_title)
    db_txt_box.append(db_sub)

    db_main_box.append(db_icon)
    db_main_box.append(db_txt_box)

    db_row.set_child(db_main_box)
    app.nav_list.append(db_row)
    content_box.append(app.nav_list)

    search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    search_box.add_css_class("sidebar-search-wrap")

    app.search_entry = Gtk.SearchEntry()
    app.search_entry.set_hexpand(True)
    app.search_entry.set_placeholder_text("Search chats...")
    app.search_entry.set_tooltip_text("Search chat history (Ctrl+F)")
    app.search_entry.connect("search-changed", app.on_search_changed)
    search_box.append(app.search_entry)
    content_box.append(search_box)

    history_label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    history_label_box.set_margin_start(14)
    history_label_box.set_margin_end(14)
    history_label_box.set_margin_top(6)
    history_label_box.set_margin_bottom(4)

    history_label = Gtk.Label(label="Chat History")
    history_label.add_css_class("sidebar-title")
    history_label.add_css_class("dim-label")
    history_label.set_halign(Gtk.Align.START)
    history_label_box.append(history_label)
    content_box.append(history_label_box)

    app.history_list = Gtk.ListBox()
    app.history_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    app.history_list.add_css_class("navigation-sidebar")
    app.history_list.connect("row-activated", app.on_history_row_activated)

    sidebar_scrolled = Gtk.ScrolledWindow()
    sidebar_scrolled.set_vexpand(True)
    sidebar_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sidebar_scrolled.set_child(app.history_list)
    content_box.append(sidebar_scrolled)

    toolbar_view.set_content(content_box)
    return toolbar_view


def build_main_content(app) -> Adw.ToolbarView:
    toolbar_view = Adw.ToolbarView()

    app.header = Adw.HeaderBar()
    app.header.add_css_class("main-header")

    app.btn_sidebar = Gtk.ToggleButton(icon_name="sidebar-show-symbolic")
    app.btn_sidebar.set_active(True)
    app.btn_sidebar.set_tooltip_text("Toggle Sidebar (F9)")
    app.split_view.bind_property(
        "show-sidebar",
        app.btn_sidebar,
        "active",
        GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
    )
    app.header.pack_start(app.btn_sidebar)

    app.btn_repair = Gtk.Button(icon_name="view-refresh-symbolic")
    app.btn_repair.set_tooltip_text("Repair Model")
    app.btn_repair.connect("clicked", app.on_repair_clicked)
    app.header.pack_end(app.btn_repair)

    app.btn_eject = Gtk.Button(icon_name="media-eject-symbolic")
    app.btn_eject.set_tooltip_text("Eject Model")
    app.btn_eject.connect("clicked", app.on_eject_clicked)
    app.header.pack_end(app.btn_eject)

    app.btn_settings = Gtk.MenuButton()
    app.btn_settings.set_icon_name("emblem-system-symbolic")
    app.btn_settings.set_tooltip_text("Chat Settings")
    app.header.pack_end(app.btn_settings)

    app.model_btn = Gtk.MenuButton()
    app.header.set_title_widget(app.model_btn)

    toolbar_view.add_top_bar(app.header)

    app.scrolled = Gtk.ScrolledWindow()
    app.scrolled.set_vexpand(True)
    app.scrolled.set_kinetic_scrolling(True)
    app.scrolled.add_css_class("chat-scroll")

    clamp_chat = Adw.Clamp()
    clamp_chat.set_maximum_size(1100)
    clamp_chat.set_tightening_threshold(800)

    app.chat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    app.chat_box.set_hexpand(True)
    app.chat_box.set_halign(Gtk.Align.FILL)
    app.chat_box.set_margin_top(18)
    app.chat_box.set_margin_bottom(18)
    app.chat_box.set_margin_start(16)
    app.chat_box.set_margin_end(16)

    clamp_chat.set_child(app.chat_box)
    app.scrolled.set_child(clamp_chat)
    toolbar_view.set_content(app.scrolled)

    bottom_bar_layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    clamp_bottom = Adw.Clamp()
    clamp_bottom.set_maximum_size(1100)
    clamp_bottom.set_tightening_threshold(800)

    bottom_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    bottom_content.set_margin_start(16)
    bottom_content.set_margin_end(16)
    bottom_content.set_margin_bottom(16)
    bottom_content.set_margin_top(8)

    app.thumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    app.thumb_box.set_margin_bottom(4)
    app.thumb_box.set_visible(False)
    bottom_content.append(app.thumb_box)

    app.input_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    app.input_box.add_css_class("input-area")

    input_container = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    input_container.add_css_class("input-view")
    input_container.set_hexpand(True)

    app.input_scroll = Gtk.ScrolledWindow()
    app.input_scroll.set_hexpand(True)
    app.input_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    app.input_scroll.set_min_content_height(36)
    app.input_scroll.set_max_content_height(150)

    app.entry = Gtk.TextView()
    app.entry.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    app.entry.set_accepts_tab(False)
    app.entry.set_valign(Gtk.Align.CENTER)

    key_ctrl = Gtk.EventControllerKey()
    key_ctrl.connect("key-pressed", app.on_key_pressed)
    app.entry.add_controller(key_ctrl)

    app.input_scroll.set_child(app.entry)
    input_container.append(app.input_scroll)

    app.btn_attach = Gtk.Button(icon_name="mail-attachment-symbolic")
    app.btn_attach.add_css_class("flat")
    app.btn_attach.set_valign(Gtk.Align.CENTER)
    app.btn_attach.set_tooltip_text("Attach Files or Images")
    app.btn_attach.connect("clicked", app.on_attach_clicked)
    input_container.append(app.btn_attach)

    drop_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)

    def _handle_drop(_t, v, _x, _y):
        import handlers
        return handlers.on_files_dropped(app, v)

    drop_target.connect("drop", _handle_drop)
    input_container.add_controller(drop_target)

    app.input_box.append(input_container)

    app.btn_send = Gtk.Button(icon_name="mail-send-symbolic")
    app.btn_send.add_css_class("circular")
    app.btn_send.add_css_class("accent-btn")
    app.btn_send.set_valign(Gtk.Align.CENTER)
    app.btn_send.connect("clicked", app.on_send)
    app.input_box.append(app.btn_send)

    bottom_content.append(app.input_box)
    clamp_bottom.set_child(bottom_content)
    bottom_bar_layout.append(clamp_bottom)

    toolbar_view.add_bottom_bar(bottom_bar_layout)
    return toolbar_view


def build_memlock_page(app) -> Adw.ToolbarView:
    toolbar = Adw.ToolbarView()

    header = Adw.HeaderBar()
    header.add_css_class("main-header")
    win_title = Adw.WindowTitle()
    win_title.set_title("FastFlowLM-gtk")
    win_title.set_subtitle("System Configuration Required")
    header.set_title_widget(win_title)
    toolbar.add_top_bar(header)

    status = Adw.StatusPage()
    status.set_icon_name("dialog-warning-symbolic")
    status.set_title("Memory Locking Required")

    conf_path = "/etc/security/limits.d/99-fastflowlm-gtk.conf"

    def _trigger_reboot(_b):
        dlg = Adw.AlertDialog(
            heading="Restart Computer?",
            body="Unsaved work in open applications may be lost. Restart now to apply the memlock limit?",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("reboot", "Restart Now")
        dlg.set_response_appearance("reboot", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.set_close_response("cancel")

        def _on_resp(_d, resp):
            if resp == "reboot":
                try:
                    subprocess.Popen(["systemctl", "reboot"])
                except OSError as e:
                    logging.error(f"Failed to reboot: {e}")

        dlg.connect("response", _on_resp)
        dlg.present(app.win)

    if os.path.exists(conf_path):
        status.set_description(
            "The installer already created the memlock configuration for you.\n\n"
            "You need to restart your computer (or log out and back in) for it to take effect.\n"
            "FastFlowLM-gtk cannot continue until unlimited memory locking is active."
        )

        btn_reboot = Gtk.Button(label="Reboot Now")
        btn_reboot.add_css_class("destructive-action")
        btn_reboot.add_css_class("pill")
        btn_reboot.set_halign(Gtk.Align.CENTER)
        btn_reboot.connect("clicked", _trigger_reboot)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(btn_reboot)
        status.set_child(box)
    else:
        status.set_description(
            "Local LLMs need unlimited memory locking (memlock) to run on the NPU.\n"
            "Your system currently restricts this.\n\n"
            "Click below to write /etc/security/limits.d/99-fastflowlm-gtk.conf, then reboot or log back in."
        )
        btn = Gtk.Button(label="Configure Automatically")
        btn.add_css_class("suggested-action")
        btn.add_css_class("pill")
        btn.set_halign(Gtk.Align.CENTER)

        btn_reboot_manual = Gtk.Button(label="Reboot Now")
        btn_reboot_manual.add_css_class("destructive-action")
        btn_reboot_manual.add_css_class("pill")
        btn_reboot_manual.set_halign(Gtk.Align.CENTER)
        btn_reboot_manual.set_margin_top(8)
        btn_reboot_manual.set_visible(False)
        btn_reboot_manual.connect("clicked", _trigger_reboot)

        async def _apply_fix_async():
            btn.set_sensitive(False)
            cmd = (
                "mkdir -p /etc/security/limits.d && "
                "echo '* - memlock unlimited' > /etc/security/limits.d/99-fastflowlm-gtk.conf && "
                "chmod 644 /etc/security/limits.d/99-fastflowlm-gtk.conf"
            )
            try:
                proc = await asyncio.create_subprocess_exec(
                    "pkexec", "sh", "-c", cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                await proc.communicate()
                if proc.returncode == 0:
                    status.set_description(
                        "Configuration applied!\n\n"
                        "Please restart your computer (or log out and back in) "
                        "for the new memory limits to take effect."
                    )
                    btn.set_visible(False)
                    btn_reboot_manual.set_visible(True)
                else:
                    btn.set_sensitive(True)
            except Exception as e:
                logging.error(f"Memlock setup failed: {e}")
                btn.set_sensitive(True)

        btn.connect("clicked", lambda _b: app.run_task(_apply_fix_async()))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(btn)
        box.append(btn_reboot_manual)
        status.set_child(box)

    toolbar.set_content(status)
    return toolbar


def build_settings_popover(app) -> Gtk.Popover:
    popover = Gtk.Popover()

    initial_pmode = getattr(app, "power_mode", "performance")
    initial_ctx = getattr(app, "context_len", 8192)
    applied_on_click = False

    main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    main_box.set_margin_start(14)
    main_box.set_margin_end(14)
    main_box.set_margin_top(14)
    main_box.set_margin_bottom(14)
    main_box.set_size_request(310, -1)

    title_lbl = Gtk.Label(label="Chat Settings")
    title_lbl.add_css_class("sidebar-title")
    title_lbl.set_halign(Gtk.Align.START)
    main_box.append(title_lbl)

    main_box.append(Gtk.Separator())

    sys_lbl = Gtk.Label(label="System Instruction")
    sys_lbl.add_css_class("sidebar-subtitle")
    sys_lbl.set_halign(Gtk.Align.START)
    main_box.append(sys_lbl)

    sys_scroll = Gtk.ScrolledWindow()
    sys_scroll.set_min_content_height(100)
    sys_scroll.set_min_content_width(280)
    sys_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sys_scroll.add_css_class("code-block")

    sys_view = Gtk.TextView()
    sys_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    sys_view.get_buffer().set_text(getattr(app, "system_prompt", "You are a helpful assistant."))
    sys_scroll.set_child(sys_view)
    main_box.append(sys_scroll)

    temp_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    temp_lbl = Gtk.Label(label="Temperature")
    temp_lbl.add_css_class("sidebar-subtitle")
    temp_lbl.set_halign(Gtk.Align.START)
    temp_lbl.set_hexpand(True)
    temp_box.append(temp_lbl)

    val_lbl = Gtk.Label(label=f"{getattr(app, 'temperature', 0.7):.1f}")
    val_lbl.add_css_class("dim-label")
    val_lbl.set_halign(Gtk.Align.END)
    temp_box.append(val_lbl)
    main_box.append(temp_box)

    temp_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.5, 0.1)
    temp_scale.set_value(getattr(app, "temperature", 0.7))
    temp_scale.set_draw_value(False)

    def on_temp_changed(scale):
        val = round(scale.get_value(), 1)
        val_lbl.set_text(f"{val:.1f}")
        app.temperature = val

    temp_scale.connect("value-changed", on_temp_changed)
    main_box.append(temp_scale)

    main_box.append(Gtk.Separator())

    hw_lbl = Gtk.Label(label="Hardware Options (Reloads Model)")
    hw_lbl.add_css_class("sidebar-subtitle")
    hw_lbl.add_css_class("dim-label")
    hw_lbl.set_halign(Gtk.Align.START)
    main_box.append(hw_lbl)

    # Power Mode dropdown (modern Gtk.DropDown)
    pmode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    pmode_lbl = Gtk.Label(label="Power Mode")
    pmode_lbl.add_css_class("sidebar-subtitle")
    pmode_lbl.set_halign(Gtk.Align.START)
    pmode_lbl.set_hexpand(True)
    pmode_box.append(pmode_lbl)

    pmode_ids = [k for k, _ in PMODE_OPTIONS]
    pmode_dropdown = Gtk.DropDown.new_from_strings([label for _, label in PMODE_OPTIONS])
    pmode_idx = pmode_ids.index(initial_pmode) if initial_pmode in pmode_ids else 2
    pmode_dropdown.set_selected(pmode_idx)
    pmode_box.append(pmode_dropdown)
    main_box.append(pmode_box)

    # Context Length dropdown (modern Gtk.DropDown)
    ctx_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    ctx_lbl = Gtk.Label(label="Context Length")
    ctx_lbl.add_css_class("sidebar-subtitle")
    ctx_lbl.set_halign(Gtk.Align.START)
    ctx_lbl.set_hexpand(True)
    ctx_box.append(ctx_lbl)

    ctx_ids = [k for k, _ in CTX_OPTIONS]
    ctx_dropdown = Gtk.DropDown.new_from_strings([label for _, label in CTX_OPTIONS])
    ctx_str = str(initial_ctx)
    ctx_idx = ctx_ids.index(ctx_str) if ctx_str in ctx_ids else 3
    ctx_dropdown.set_selected(ctx_idx)
    ctx_box.append(ctx_dropdown)
    main_box.append(ctx_box)

    def _commit_settings():
        buf = sys_view.get_buffer()
        start, end = buf.get_bounds()
        app.system_prompt = buf.get_text(start, end, True).strip()
        app.temperature = round(temp_scale.get_value(), 1)

        old_pmode = getattr(app, "power_mode", "performance")
        old_ctx = getattr(app, "context_len", 8192)

        sel_p = pmode_dropdown.get_selected()
        new_pmode = pmode_ids[sel_p] if 0 <= sel_p < len(pmode_ids) else "performance"

        sel_c = ctx_dropdown.get_selected()
        new_ctx = int(ctx_ids[sel_c]) if 0 <= sel_c < len(ctx_ids) else 8192

        app.power_mode = new_pmode
        app.context_len = new_ctx
        app.save_config()
        if app.history:
            app.save_session()

        if new_pmode != old_pmode or new_ctx != old_ctx:
            if getattr(app, "current_model", None) and app.current_model != "none":
                app.server_process = flm.start_flm_serve(
                    app.current_model,
                    app.server_process,
                    pmode=app.power_mode,
                    ctx_len=app.context_len,
                )
                display.add_system_message(
                    app,
                    f"Reloading {app.current_model} ({app.power_mode}, {app.context_len} tokens)...",
                )
                app.run_task(app.wait_for_server())

    btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_box.set_margin_top(8)

    btn_reset = Gtk.Button(label="Reset")
    btn_reset.add_css_class("flat")

    def on_reset(_btn):
        sys_view.get_buffer().set_text("You are a helpful assistant.")
        temp_scale.set_value(0.7)
        pmode_dropdown.set_selected(pmode_ids.index("performance"))
        ctx_dropdown.set_selected(ctx_ids.index("8192"))

    btn_reset.connect("clicked", on_reset)
    btn_box.append(btn_reset)

    btn_export = Gtk.Button(label="Export MD")
    btn_export.add_css_class("flat")

    def on_export(_btn):
        nonlocal applied_on_click
        applied_on_click = True
        popover.popdown()
        import handlers
        handlers.on_export_clicked(app)

    btn_export.connect("clicked", on_export)
    btn_box.append(btn_export)

    btn_box.append(Gtk.Box(hexpand=True))

    btn_apply = Gtk.Button(label="Apply")
    btn_apply.add_css_class("suggested-action")
    btn_apply.add_css_class("pill")

    def on_apply(_btn):
        nonlocal applied_on_click
        applied_on_click = True
        _commit_settings()
        popover.popdown()

    btn_apply.connect("clicked", on_apply)
    btn_box.append(btn_apply)

    main_box.append(btn_box)

    def on_closed(_p):
        nonlocal applied_on_click
        if applied_on_click:
            applied_on_click = False
            return
        _commit_settings()

    popover.connect("closed", on_closed)
    popover.set_child(main_box)
    return popover


def update_settings_ui(app) -> None:
    if hasattr(app, "btn_settings"):
        popover = build_settings_popover(app)
        app.btn_settings.set_popover(popover)

        has_session = not getattr(app, "is_welcome_screen", False)
        app.btn_settings.set_visible(has_session)
