# Chat session persistence (atomic JSON read/write)
import json
import logging
import os
import time

from gi.repository import GLib

import display


def save_session(app) -> None:
    if not app.history:
        return

    if not app.current_session_id:
        app.current_session_id = str(int(time.time()))

    title = "Untitled Chat"
    for msg in app.history:
        if msg.get("role") == "user":
            content = str(msg.get("content", ""))
            title = content[:40].replace("\n", " ") + ("..." if len(content) > 40 else "")
            break

    existing_model = app.current_model if app.current_model else "none"

    data = {
        "id": app.current_session_id,
        "title": title,
        "model": existing_model,
        "system_prompt": getattr(app, "system_prompt", "You are a helpful assistant."),
        "temperature": getattr(app, "temperature", 0.7),
        "messages": app.history,
    }

    os.makedirs(app.history_dir, exist_ok=True)
    path = os.path.join(app.history_dir, f"{app.current_session_id}.json")
    tmp_path = f"{path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, path)

        meta = next((m for m in app.sessions_metadata if m["id"] == app.current_session_id), None)
        if meta:
            if meta["title"] != title or meta["model"] != data["model"]:
                meta["title"] = title
                meta["model"] = data["model"]
                app.update_history_ui()
        else:
            app.sessions_metadata.insert(
                0, {"id": data["id"], "title": data["title"], "model": data["model"]}
            )
            app.update_history_ui()
    except Exception as e:
        logging.error(f"Error saving session: {e}")
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        GLib.idle_add(display.add_system_message, app, "Warning: Failed to save session data.")


def load_history_metadata(app) -> None:
    app.sessions_metadata = []
    if not os.path.exists(app.history_dir):
        return
    files = [f for f in os.listdir(app.history_dir) if f.endswith(".json")]
    files.sort(key=lambda f: os.path.getmtime(os.path.join(app.history_dir, f)), reverse=True)
    for f in files:
        try:
            path = os.path.join(app.history_dir, f)
            with open(path, "r", encoding="utf-8") as jf:
                data = json.load(jf)
            if not isinstance(data, dict):
                continue
            app.sessions_metadata.append({
                "id": str(data.get("id", f.replace(".json", ""))),
                "title": str(data.get("title", "Untitled Chat")),
                "model": str(data.get("model", "unknown")),
            })
        except Exception as e:
            logging.error(f"Error loading session {f}: {e}")
    app.update_history_ui()
