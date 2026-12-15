import asyncio
import re
from typing import Optional


async def gio_async(obj, method_name, *args):
    """Adapter to await GIO *_async methods on the GLib event loop."""
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def callback(source, res, *user_data):
        try:
            finish_name = method_name.replace("_async", "") + "_finish"
            finish_method = getattr(source, finish_name)
            result = finish_method(res)

            def _set_result(res=result):
                if not future.done():
                    future.set_result(res)

            loop.call_soon_threadsafe(_set_result)
        except Exception as e:
            def _set_exception(err=e):
                if not future.done():
                    future.set_exception(err)

            loop.call_soon_threadsafe(_set_exception)

    getattr(obj, method_name)(*args, callback)
    return await future


CSS = """
:root {
    --semantic-green: #30d158;
    --semantic-yellow: #ffd60a;
    --semantic-red: #ff3b30;
    --warning-red: #e01b24;
    --flm-sidebar-bg: color-mix(in srgb, var(--window-bg-color) 98%, var(--window-fg-color));
    --installed-badge-fg: #30d158;
    --installed-badge-bg: rgba(48, 209, 88, 0.12);
    --vlm-badge-fg: #ab47bc;
    --vlm-badge-bg: rgba(171, 71, 188, 0.12);
    --download-badge-fg: #f5c211;
    --download-badge-bg: rgba(245, 194, 17, 0.12);
}

/* Window & background */
window.fastflowlm-win {
    background-color: var(--window-bg-color);
}

/* Header bars */
.main-header,
.sidebar-header {
    background-color: transparent;
    box-shadow: none;
    border-bottom: none;
}

/* Chat background */
.chat-scroll {
    background-color: var(--window-bg-color);
}

.system-status {
    font-size: 12px;
    font-weight: 600;
    color: color-mix(in srgb, var(--window-fg-color) 55%, transparent);
}

/* Chat bubbles */
.user-bubble,
.assistant-bubble {
    padding: 14px 18px;
    margin: 8px 12px;
    border: 1px solid transparent;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.03);
    border-radius: 16px;
}

.user-bubble {
    background-image: linear-gradient(
        to bottom right,
        var(--accent-bg-color),
        color-mix(in srgb, var(--accent-bg-color) 86%, black)
    );
    color: var(--accent-fg-color);
    border-bottom-right-radius: 4px;
}

.assistant-bubble {
    background-color: color-mix(in srgb, var(--window-fg-color) 3%, transparent);
    color: var(--window-fg-color);
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
    border-bottom-left-radius: 4px;
    transition: background-color 0.25s ease, border-color 0.25s ease;
}

.assistant-bubble:hover {
    background-color: color-mix(in srgb, var(--window-fg-color) 4.5%, transparent);
    border-color: color-mix(in srgb, var(--window-fg-color) 12%, transparent);
}

/* Avatars */
.avatar-box {
    margin-top: 8px;
    min-width: 32px;
    min-height: 32px;
    border-radius: 50%;
    background-color: color-mix(in srgb, var(--window-fg-color) 6%, transparent);
    color: color-mix(in srgb, var(--window-fg-color) 60%, transparent);
    transition: background-color 0.2s ease;
    padding: 0;
}

.avatar-box.avatar-user {
    background-color: color-mix(in srgb, var(--accent-bg-color) 12%, transparent);
    color: var(--accent-bg-color);
}

.avatar-box image {
    padding: 0;
    margin: 0;
    border-radius: 50%;
}

/* Bubble header */
.bubble-header {
    border-bottom: 1px solid color-mix(in srgb, var(--window-fg-color) 6%, transparent);
    padding-bottom: 4px;
    margin-bottom: 8px;
}

.user-bubble .bubble-header {
    border-bottom-color: color-mix(in srgb, var(--accent-fg-color) 15%, transparent);
}

.bubble-model-label {
    font-weight: bold;
    font-size: 11px;
    color: var(--accent-bg-color);
}

.bubble-user-label {
    font-weight: bold;
    font-size: 11px;
    color: color-mix(in srgb, var(--accent-fg-color) 75%, transparent);
}

/* Bubble action buttons */
.bubble-action-btn {
    opacity: 0.0;
    min-height: 24px;
    min-width: 24px;
    padding: 0;
    margin: 0;
    border-radius: 6px;
    transition: opacity 0.25s ease, background-color 0.2s ease, color 0.2s ease, transform 0.15s ease;
}

.bubble-action-btn image {
    color: color-mix(in srgb, var(--window-fg-color) 45%, transparent);
    margin: 0;
    padding: 0;
    transition: color 0.2s ease;
}

.user-bubble:hover .bubble-action-btn,
.assistant-bubble:hover .bubble-action-btn {
    opacity: 0.65;
}

.bubble-action-btn:hover {
    opacity: 1.0;
    background-color: color-mix(in srgb, var(--window-fg-color) 8%, transparent);
}

.bubble-action-btn:hover image {
    color: var(--accent-bg-color);
}

.user-bubble .bubble-action-btn image {
    color: color-mix(in srgb, var(--accent-fg-color) 65%, transparent);
}

.user-bubble .bubble-action-btn:hover {
    background-color: color-mix(in srgb, var(--accent-fg-color) 15%, transparent);
}

.user-bubble .bubble-action-btn:hover image {
    color: var(--accent-fg-color);
}

/* Input area */
.input-area {
    padding: 12px 20px;
    background-color: var(--window-bg-color);
    border-top: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
}

.input-view {
    border-radius: 24px;
    padding: 6px 16px;
    background-color: color-mix(in srgb, var(--window-fg-color) 4%, transparent);
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
    box-shadow: none;
    transition: border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.2s ease;
}

.input-view:focus-within {
    border-color: var(--accent-bg-color);
    box-shadow:
        0 0 0 3px color-mix(in srgb, var(--accent-bg-color) 15%, transparent),
        0 4px 12px color-mix(in srgb, var(--window-fg-color) 5%, transparent);
    background-color: var(--view-bg-color);
}

.input-view textview {
    font-size: 13.5px;
    line-height: 1.45;
}

.input-view textview,
.input-view textview text,
.input-view textview border,
.input-view scrolledwindow {
    background-color: transparent;
    background-image: none;
    border-style: none;
    box-shadow: none;
}

textview.locked-entry text {
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
    font-style: italic;
}

/* Accent & circular buttons */
.accent-btn,
button.suggested-action {
    background-color: var(--accent-bg-color);
    color: var(--accent-fg-color);
    transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
}

.accent-btn:hover,
button.suggested-action:hover {
    background-color: color-mix(in srgb, var(--accent-bg-color) 85%, white);
}

.accent-btn:not(.circular):hover,
button.suggested-action:not(.circular):hover {
    transform: translateY(-4px);
    box-shadow: 0 8px 16px color-mix(in srgb, var(--accent-bg-color) 30%, transparent);
}

.accent-btn:not(.circular):active,
button.suggested-action:not(.circular):active {
    transform: translateY(-1px);
}

button.circular {
    min-width: 38px;
    min-height: 38px;
    border-radius: 50%;
    padding: 0;
}

button.circular image {
    margin: 0;
    padding: 0;
}

/* Attachment button */
.input-view button.flat {
    min-width: 32px;
    min-height: 32px;
    border-radius: 50%;
    padding: 0;
}

.input-view button.flat image {
    margin: 0;
    padding: 0;
}

.input-view button {
    color: var(--accent-bg-color);
    transition: color 0.2s ease;
}

.input-view button:disabled {
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
}

.input-view button:hover {
    color: color-mix(in srgb, var(--accent-bg-color) 82%, white);
}

/* Code blocks */
.code-block {
    font-family: monospace;
    background-color: color-mix(in srgb, var(--window-fg-color) 5%, transparent);
    border-radius: 8px;
    padding: 10px;
    margin: 4px 0;
}

/* Attachment thumbnails */
.rounded-image-thumbnail,
.rounded-file-thumbnail {
    border-radius: 8px;
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 15%, transparent);
    background-color: var(--view-bg-color);
    padding: 2px;
}

.thumbnail-container {
    border-radius: 8px;
    background-color: color-mix(in srgb, var(--window-fg-color) 5%, transparent);
    padding: 4px;
}

.remove-attachment-btn {
    opacity: 0.7;
}

.remove-attachment-btn:hover {
    opacity: 1.0;
    color: var(--semantic-red);
}

/* Progress bars */
progressbar progress {
    background-color: var(--accent-bg-color);
    border-radius: 6px;
}

progressbar trough {
    background-color: color-mix(in srgb, var(--window-fg-color) 15%, transparent);
    border-radius: 6px;
    min-height: 12px;
}

progressbar text {
    color: var(--window-fg-color);
    font-weight: bold;
    font-size: 11px;
}

.download-row {
    background-color: color-mix(in srgb, var(--window-fg-color) 3%, transparent);
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
    border-radius: 14px;
    padding: 10px 14px;
    margin: 8px 0;
}

/* Sidebar action buttons */
.delete-btn,
.delete-btn image {
    color: color-mix(in srgb, var(--window-fg-color) 50%, transparent);
    transition: color 0.2s ease;
}

.delete-btn:hover,
.delete-btn:hover image {
    color: var(--semantic-red);
}

.favorite-btn,
.favorite-btn image {
    color: color-mix(in srgb, var(--window-fg-color) 30%, transparent);
    transition: color 0.2s ease;
}

.favorite-btn.active,
.favorite-btn.active image,
.favorite-btn:hover,
.favorite-btn:hover image {
    color: var(--semantic-yellow);
}

/* Model picker */
.model-picker-header {
    font-weight: bold;
    font-size: 10px;
    letter-spacing: 0.6px;
    color: color-mix(in srgb, var(--window-fg-color) 45%, transparent);
    padding: 8px 14px 4px 14px;
}

.model-picker-list {
    background-color: transparent;
    padding: 4px;
}

.model-picker-row {
    border-radius: 8px;
    margin: 2px 6px;
    padding: 2px;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}

.model-picker-row:hover {
    background-color: color-mix(in srgb, var(--window-fg-color) 5%, transparent);
}

.model-picker-row.selected-model-row {
    background-color: color-mix(in srgb, var(--accent-bg-color) 8%, transparent);
}

.model-picker-row.selected-model-row:hover {
    background-color: color-mix(in srgb, var(--accent-bg-color) 12%, transparent);
}

.model-icon {
    color: color-mix(in srgb, var(--window-fg-color) 70%, transparent);
    margin-left: 6px;
}

.selected-model-row .model-icon {
    color: var(--accent-bg-color);
}

.model-name-label {
    font-weight: 600;
    font-size: 14px;
    color: var(--window-fg-color);
}

.selected-model-row .model-name-label {
    color: var(--accent-bg-color);
}

.uninstalled-model-label {
    color: color-mix(in srgb, var(--window-fg-color) 60%, transparent);
}

.model-logo-img {
    border-radius: 50%;
    margin-left: 6px;
}

.vlm-inline-icon {
    -gtk-icon-size: 13px;
    opacity: 0.85;
}

/* Model badges */
.model-badge {
    font-size: 9px;
    font-weight: bold;
    border-radius: 6px;
    padding: 2px 6px;
    margin-right: 4px;
    text-transform: uppercase;
}

.model-badge image {
    -gtk-icon-size: 11px;
}

.model-badge.badge-installed {
    background-color: var(--installed-badge-bg);
    color: var(--installed-badge-fg);
}

.model-badge.badge-vlm {
    background-color: var(--vlm-badge-bg);
    color: var(--vlm-badge-fg);
}

.model-badge.badge-available {
    background-color: color-mix(in srgb, var(--window-fg-color) 8%, transparent);
    color: color-mix(in srgb, var(--window-fg-color) 60%, transparent);
}

.model-badge.badge-downloading {
    background-color: var(--download-badge-bg);
    color: var(--download-badge-fg);
}

.model-badge.badge-active {
    background-color: color-mix(in srgb, var(--accent-bg-color) 15%, transparent);
    color: var(--accent-bg-color);
}

/* Model picker row buttons */
.model-check-icon {
    color: var(--accent-bg-color);
    margin-right: 6px;
}

.model-picker-row button.flat {
    border-radius: 6px;
    min-height: 28px;
    min-width: 28px;
    padding: 0;
    transition: background-color 0.2s ease, color 0.2s ease, transform 0.15s ease;
}

.model-picker-row button.flat image {
    margin: 0;
    padding: 0;
}

.model-picker-row button.flat:hover {
    background-color: color-mix(in srgb, var(--window-fg-color) 8%, transparent);
}

.model-picker-row button.flat.download-btn {
    color: var(--accent-bg-color);
}

.model-picker-row button.flat.download-btn:hover {
    color: color-mix(in srgb, var(--accent-bg-color) 85%, white);
}

.model-picker-row button.flat.delete-btn {
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
}

.model-picker-row button.flat.delete-btn:hover {
    color: var(--semantic-red);
}

.model-picker-row button.flat.info-btn {
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
}

.model-picker-row button.flat.info-btn:hover {
    color: var(--accent-bg-color);
}

/* Navigation & sidebar (arch-gtk style) */
.sidebar-pane {
    background-color: var(--flm-sidebar-bg);
    border-right: 1px solid color-mix(in srgb, var(--window-fg-color) 5%, transparent);
}

.sidebar-pane scrolledwindow,
.sidebar-pane scrolledwindow viewport,
.sidebar-pane listbox,
.navigation-sidebar {
    background-color: transparent;
}

.sidebar-search-wrap {
    padding: 4px 10px 8px 10px;
}

.sidebar-search-wrap entry {
    min-height: 32px;
    border-radius: 10px;
    font-size: 13px;
}

.navigation-sidebar row {
    border-radius: 10px;
    margin: 2px 8px;
    padding: 8px 12px;
    transition: all 0.2s ease;
}

.navigation-sidebar row:hover {
    background-color: color-mix(in srgb, var(--window-fg-color) 5%, transparent);
}

.navigation-sidebar row:selected {
    background-color: color-mix(in srgb, var(--accent-bg-color) 14%, transparent);
    color: var(--accent-bg-color);
}

.navigation-sidebar row:selected .sidebar-title {
    color: var(--accent-bg-color);
    font-weight: 700;
}

.navigation-sidebar row:selected .sidebar-subtitle {
    color: color-mix(in srgb, var(--accent-bg-color) 75%, transparent);
}

.navigation-sidebar row:selected .favorite-btn,
.navigation-sidebar row:selected .delete-btn {
    color: color-mix(in srgb, var(--accent-bg-color) 70%, transparent);
}

.sidebar-title {
    font-size: 13.5px;
    font-weight: 700;
}

.sidebar-subtitle {
    font-size: 11.5px;
}

/* Dashboard hero banner */
.hero-box {
    padding: 24px;
    margin-bottom: 16px;
    background: radial-gradient(
        circle at top center,
        color-mix(in srgb, var(--accent-bg-color) 18%, transparent) 0%,
        color-mix(in srgb, var(--accent-bg-color) 5%, transparent) 40%,
        transparent 100%
    );
    border-radius: 24px;
    border: 1px solid color-mix(in srgb, var(--accent-bg-color) 15%, transparent);
}

.hero-icon {
    color: var(--accent-bg-color);
    -gtk-icon-shadow: 0 0 20px color-mix(in srgb, var(--accent-bg-color) 50%, transparent);
}

.hero-title {
    font-size: 30px;
    font-weight: 1000;
    letter-spacing: -1.2px;
    color: var(--window-fg-color);
    text-shadow: 0 2px 4px rgba(0, 0, 0, 0.15);
}

.hero-subtitle {
    font-size: 13px;
    font-weight: 700;
    color: color-mix(in srgb, var(--window-fg-color) 45%, transparent);
}

.hero-cpu-badge {
    background-color: color-mix(in srgb, var(--accent-bg-color) 10%, transparent);
    color: var(--accent-bg-color);
    border: 1px solid color-mix(in srgb, var(--accent-bg-color) 25%, transparent);
    border-radius: 8px;
    padding: 2px 10px;
    font-weight: 900;
    font-size: 11px;
    margin-left: 8px;
}

.live-status-pill {
    background-color: color-mix(in srgb, var(--semantic-green) 20%, transparent);
    color: var(--semantic-green);
    border: 1px solid color-mix(in srgb, var(--semantic-green) 40%, transparent);
    border-radius: 14px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}

/* Diagnostics banner */
.diagnostic-row {
    border-radius: 14px;
    padding: 12px 16px;
    margin-bottom: 16px;
    transition: all 0.2s ease;
}

.diagnostic-row.success {
    background-color: color-mix(in srgb, var(--semantic-green) 8%, transparent);
    border: 1px solid color-mix(in srgb, var(--semantic-green) 24%, transparent);
    color: var(--semantic-green);
}

.diagnostic-row.warning {
    background-color: color-mix(in srgb, var(--semantic-yellow) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--semantic-yellow) 28%, transparent);
    color: var(--semantic-yellow);
}

.diagnostic-row.error {
    background-color: color-mix(in srgb, var(--semantic-red) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--semantic-red) 28%, transparent);
    color: var(--semantic-red);
}

.diagnostic-row-title {
    font-weight: bold;
    font-size: 13px;
    margin-bottom: 2px;
}

.diagnostic-row-subtitle {
    font-size: 11.5px;
    opacity: 0.88;
}

/* Glassmorphic monitor cards (arch-gtk style) */
.monitor-card {
    background-color: color-mix(in srgb, var(--window-fg-color) 3%, transparent);
    background-image: linear-gradient(
        145deg,
        color-mix(in srgb, var(--window-fg-color) 2%, transparent),
        transparent
    );
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
    border-radius: 20px;
    padding: 16px;
    transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.03);
}

.monitor-card:hover {
    background-color: color-mix(in srgb, var(--window-fg-color) 6%, transparent);
    border-color: color-mix(in srgb, var(--accent-bg-color) 35%, transparent);
    transform: translateY(-4px);
    box-shadow: 0 8px 16px rgba(0, 0, 0, 0.08);
}

.monitor-name-label {
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.5px;
    text-transform: uppercase;
    color: color-mix(in srgb, var(--window-fg-color) 45%, transparent);
}

.monitor-limit-badge {
    font-size: 9.5px;
    font-weight: bold;
    color: var(--accent-bg-color);
    background-color: color-mix(in srgb, var(--accent-bg-color) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--accent-bg-color) 20%, transparent);
    border-radius: 8px;
    padding: 2px 6px;
}

.monitor-value-label {
    font-size: 24px;
    font-weight: 900;
    color: var(--accent-bg-color);
    font-variant-numeric: tabular-nums;
}

.monitor-unit-label {
    font-size: 12px;
    font-weight: bold;
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
    margin-bottom: 3px;
}

.monitor-icon {
    color: color-mix(in srgb, var(--window-fg-color) 40%, transparent);
    margin-right: 6px;
    -gtk-icon-size: 16px;
}

/* Category headers */
.section-title-box {
    margin-top: 8px;
    margin-bottom: 8px;
    padding: 0 4px;
}

.section-title-label {
    font-size: 15px;
    font-weight: bold;
    color: var(--window-fg-color);
}

.category-icon {
    color: var(--accent-bg-color);
    margin-right: 8px;
    -gtk-icon-size: 18px;
}

/* Usage progress bars */
progressbar.usage-bar {
    min-height: 8px;
    margin-top: 8px;
    margin-bottom: 4px;
}

progressbar.usage-bar trough {
    border-radius: 4px;
    background-color: color-mix(in srgb, var(--window-fg-color) 6%, transparent);
    min-height: 8px;
    border: none;
}

progressbar.usage-bar progress {
    border-radius: 4px;
    min-height: 8px;
    border: none;
    transition: background-color 0.4s ease;
    background-color: var(--accent-bg-color);
}

progressbar.usage-bar.low progress {
    background-color: var(--semantic-green);
    box-shadow: 0 0 12px color-mix(in srgb, var(--semantic-green) 30%, transparent);
}

progressbar.usage-bar.medium progress {
    background-color: var(--semantic-yellow);
    box-shadow: 0 0 12px color-mix(in srgb, var(--semantic-yellow) 30%, transparent);
}

progressbar.usage-bar.high progress {
    background-color: var(--semantic-red);
    box-shadow: 0 0 12px color-mix(in srgb, var(--semantic-red) 30%, transparent);
}

progressbar.usage-bar.bottleneck progress {
    background-color: var(--semantic-red);
    box-shadow: 0 0 20px color-mix(in srgb, var(--semantic-red) 70%, transparent);
}

/* Chat bubble image attachments */
.rounded-image {
    border-radius: 12px;
    border: 1px solid color-mix(in srgb, var(--window-fg-color) 8%, transparent);
}
"""


def get_model_logo_file(model_name: str) -> Optional[str]:
    if not model_name:
        return None
    model_name_lower = model_name.lower()

    if "qwen" in model_name_lower:
        return "qwen.png"
    elif "gemini" in model_name_lower or "google" in model_name_lower or "gemma" in model_name_lower:
        return "gemini.png"
    elif "llama" in model_name_lower:
        return "llama.png"
    elif "deepseek" in model_name_lower:
        return "deepseek.png"
    elif "liquid" in model_name_lower or "lfm" in model_name_lower:
        return "liquid.png"
    elif "whisper" in model_name_lower:
        return "whisper.png"
    elif "nanbeige" in model_name_lower:
        return "nanbeige.png"
    elif "gpt-oss" in model_name_lower:
        return "gpt_oss.png"
    elif "mistral" in model_name_lower:
        return "mistral.png"
    elif "phi" in model_name_lower:
        return "phi.png"
    return None


def markdown_to_pango(text: str) -> str:
    if not text:
        return ""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # Protect inline code spans before bold/italic rules so underscores in identifiers stay intact
    code_spans = []

    def _stash_code(match):
        idx = len(code_spans)
        code_spans.append(f"<tt>{match.group(1)}</tt>")
        return f"\x00CODE{idx}\x00"

    text = re.sub(r"`([^`\n]+)`", _stash_code, text)

    # Bold
    text = re.sub(r"\*\*(?!\s)(.+?)(?<!\s)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\w)__(?!\s)(.+?)(?<!\s)__(?!\w)", r"<b>\1</b>", text)

    # Italics (word-boundary guarded for underscores so snake_case names stay intact)
    text = re.sub(r"\*(?!\s)([^*\n]+?)(?<!\s)\*", r"<i>\1</i>", text)
    text = re.sub(r"(?<!\w)_(?!\s)([^_\n]+?)(?<!\s)_(?!\w)", r"<i>\1</i>", text)

    # Restore inline code spans
    for idx, span in enumerate(code_spans):
        text = text.replace(f"\x00CODE{idx}\x00", span)

    # Bullet lists
    lines = text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("- ") or stripped.startswith("* "):
            lines[i] = re.sub(r"^(\s*)[-\*]\s+", r"\1• ", line)
    return "\n".join(lines)


def looks_like_code(text: str) -> bool:
    lines = text.split("\n")
    if len(lines) < 2:
        return False

    score = 0

    high_signal = [
        r"def\s+\w+\(.*\):",
        r"if\s+__name__\s*==\s*",
        r"#include\s*[<\"]",
        r"int\s+main\s*\(",
        r"void\s+\w+\s*\(",
        r"public\s+class\s+\w+",
        r"const\s+\w+\s*=\s*\(.*\)\s*=>",
        r"#!/bin/\w+",
    ]

    mid_signal = [
        r"^import\s+\w+",
        r"^from\s+\w+\s+import",
        r"console\.log\(",
        r"std::\w+",
        r"printf\(",
        r"cout\s*<<",
        r"export\s+\w+=",
        r"apt-get\s+install",
        r"pacman\s+-S",
    ]

    for line in lines:
        line = line.strip()
        if not line:
            continue

        for pattern in high_signal:
            if re.search(pattern, line):
                score += 15
        for pattern in mid_signal:
            if re.search(pattern, line):
                score += 5

        if any(line.endswith(c) for c in [";", "{", "}", ":", ")"]):
            score += 3
        if line.startswith("    ") or line.startswith("\t"):
            score += 3

    return score >= 40


def parse_message(text: str):
    if not text:
        return [("text", "", None)]

    if "```" in text:
        pattern = re.compile(r"```([A-Za-z0-9_+#.-]+)?[ \t]*\r?\n?(.*?)```", re.DOTALL)
        chunks = []
        last_end = 0

        py_keywords = {"import", "from", "def", "class", "print", "if __name__"}
        sh_keywords = {"sudo", "apt", "pacman", "ls", "grep", "cd", "export", "echo"}
        c_keywords = {"#include", "int main", "void ", "char*", "printf"}

        for match in pattern.finditer(text):
            if match.start() > last_end:
                chunks.append(("text", text[last_end:match.start()], None))

            language = match.group(1)
            code = match.group(2)

            if not language:
                code_lower = code.lower()
                if any(k in code_lower for k in py_keywords):
                    language = "python3"
                elif any(k in code_lower for k in sh_keywords):
                    language = "sh"
                elif any(k in code_lower for k in c_keywords):
                    language = "c"
                else:
                    language = "text"

            chunks.append(("code", code.strip(), language))
            last_end = match.end()

        if last_end < len(text):
            chunks.append(("text", text[last_end:], None))
        return chunks

    if looks_like_code(text):
        return [("code", text.strip(), "text")]

    return [("text", text, None)]
