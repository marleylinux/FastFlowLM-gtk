# Theme palettes and dynamic CSS variable injection (GTK 4.16+ / Libadwaita 1.6+)
import json
import os

THEME_PALETTES = {
    "default": {
        "accent": None,
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.12)",
        "vlm_fg": "#ab47bc",
        "vlm_bg": "rgba(171, 71, 188, 0.12)",
        "download_fg": "#f5c211",
        "download_bg": "rgba(245, 194, 17, 0.12)",
    },
    "ryzen": {
        "accent": "#ed1c24",
        "accent_text": "#ed1c24",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#ed1c24",
        "vlm_bg": "rgba(237, 28, 36, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
    "geforce": {
        "accent": "#76b900",
        "accent_text": "#76b900",
        "accent_fg": "#0b1400",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#76b900",
        "vlm_bg": "rgba(118, 185, 0, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
    "intel": {
        "accent": "#0071c5",
        "accent_text": "#1e90ff",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#00c7fd",
        "vlm_bg": "rgba(0, 199, 253, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
    "arch": {
        "accent": "#1793d1",
        "accent_text": "#1793d1",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#c084fc",
        "vlm_bg": "rgba(192, 132, 252, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
    "saints": {
        "accent": "#7c3aed",
        "accent_text": "#7c3aed",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#a855f7",
        "vlm_bg": "rgba(168, 85, 247, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
    "noctua": {
        "accent": "#653025",
        "accent_text": "#c68b59",
        "accent_fg": "#f5ebe0",
        "installed_fg": "#30d158",
        "installed_bg": "rgba(48, 209, 88, 0.14)",
        "vlm_fg": "#e7ceb5",
        "vlm_bg": "rgba(231, 206, 181, 0.14)",
        "download_fg": "#ffd60a",
        "download_bg": "rgba(255, 214, 10, 0.14)",
    },
}


def load_theme_name() -> str:
    config_path = os.path.expanduser("~/.config/flm/theme.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                name = data.get("theme_name", "default")
                if isinstance(name, str) and name in THEME_PALETTES:
                    return name
        except Exception:
            pass
    return "default"


def build_theme_css(theme_name: str) -> str:
    palette = THEME_PALETTES.get(theme_name, THEME_PALETTES["default"])
    accent = palette["accent"]

    root_vars = [
        f"--installed-badge-fg: {palette['installed_fg']};",
        f"--installed-badge-bg: {palette['installed_bg']};",
        f"--vlm-badge-fg: {palette['vlm_fg']};",
        f"--vlm-badge-bg: {palette['vlm_bg']};",
        f"--download-badge-fg: {palette['download_fg']};",
        f"--download-badge-bg: {palette['download_bg']};",
    ]

    extra_rules = []
    if theme_name != "default" and accent:
        accent_fg = palette.get("accent_fg", "#ffffff")
        accent_text = palette.get("accent_text") or accent
        root_vars.extend([
            f"--accent-bg-color: {accent};",
            f"--accent-fg-color: {accent_fg};",
            f"--accent-color: {accent_text};",
        ])
        extra_rules.extend([
            ".suggested-action { background-color: var(--accent-bg-color); color: var(--accent-fg-color); }",
            ".accent-btn { background-color: var(--accent-bg-color); color: var(--accent-fg-color); }",
            "selection { background-color: var(--accent-bg-color); color: var(--accent-fg-color); }",
        ])

    return ":root {\n    " + "\n    ".join(root_vars) + "\n}\n" + "\n".join(extra_rules)


def apply_theme(app, theme_name: str) -> None:
    css = build_theme_css(theme_name)
    provider = getattr(app, "theme_css_provider", None) or app.css_provider
    provider.load_from_string(css)
