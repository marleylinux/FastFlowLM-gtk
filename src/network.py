# Network client for local FastFlowLM OpenAI-compatible streaming API
import asyncio
import json
import logging
from typing import List

from gi.repository import GLib, Soup

import utils


async def _read_stream_bytes(stream, max_bytes: int = 8192) -> bytes:
    """Read up to max_bytes from a Gio.InputStream using read_bytes_async."""
    data = bytearray()
    try:
        while len(data) < max_bytes:
            chunk_size = min(4096, max_bytes - len(data))
            gbytes = await utils.gio_async(
                stream, "read_bytes_async", chunk_size, GLib.PRIORITY_DEFAULT, None
            )
            if not gbytes:
                break
            raw = gbytes.get_data()
            if not raw:
                break
            data.extend(raw)
    except Exception as e:
        logging.debug(f"Error reading error stream body: {e}")
    return bytes(data)


async def get_ai_response(app, bubble, thinking_label, messages: List[dict]):
    payload = {
        "model": app.current_model,
        "messages": messages,
        "stream": True,
    }

    if hasattr(app, "temperature") and app.temperature is not None:
        payload["temperature"] = app.temperature

    # Retry a few times in case the local server is still warming up
    for attempt in range(5):
        try:
            msg = Soup.Message.new("POST", f"{app.BASE_URL}/chat/completions")
            msg.set_request_body_from_bytes(
                "application/json", GLib.Bytes.new(json.dumps(payload).encode("utf-8"))
            )

            stream = await utils.gio_async(
                app.session, "send_async", msg, GLib.PRIORITY_DEFAULT, None
            )

            status = msg.get_status()
            if status == Soup.Status.OK:
                return stream

            # libsoup3 streams the body via GInputStream, so read it before closing
            response_body = b""
            if stream:
                try:
                    response_body = await _read_stream_bytes(stream)
                except Exception:
                    pass
                try:
                    stream.close(None)
                except Exception:
                    pass

            error_detail = None
            if response_body:
                try:
                    err_data = json.loads(response_body.decode("utf-8"))
                    if isinstance(err_data, dict):
                        if "error" in err_data:
                            err_obj = err_data["error"]
                            if isinstance(err_obj, dict):
                                error_detail = (
                                    err_obj.get("message")
                                    or err_obj.get("msg")
                                    or str(err_obj)
                                )
                            else:
                                error_detail = str(err_obj)
                        elif "message" in err_data:
                            error_detail = str(err_data["message"])
                        elif "detail" in err_data:
                            error_detail = str(err_data["detail"])
                except (json.JSONDecodeError, UnicodeDecodeError):
                    error_detail = response_body[:200].decode("utf-8", errors="replace")

            logging.warning(
                f"Server returned status {status} on attempt {attempt + 1}. Body: {response_body[:200]}"
            )

            # Non-transient client error: no point retrying
            if status != Soup.Status.NONE and status < 500:
                if status == Soup.Status.BAD_REQUEST:
                    msg_text = "Bad Request (Status 400)"
                    if error_detail:
                        msg_text += f": {error_detail}"
                    else:
                        msg_text += (
                            ".\n\nHint: Your attachments or chat history might be too large. "
                            "Try starting a new chat, or attach smaller/fewer files."
                        )
                    raise RuntimeError(msg_text)
                if error_detail:
                    raise RuntimeError(f"Server error ({int(status)}): {error_detail}")
                break

        except RuntimeError:
            raise
        except Exception as e:
            logging.warning(f"Connection attempt {attempt + 1} failed: {e}")

        if attempt < 4:
            await asyncio.sleep(1.5)

    return None
