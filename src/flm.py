import json
import logging
import os
import socket
import subprocess
import threading
import time
from typing import Dict, List, Optional

import psutil

MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB cap before rotating server.log


def _c_locale_env() -> dict:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    return env


def get_all_models() -> List[Dict]:
    try:
        res = subprocess.run(
            ["flm", "list", "--json"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
            env=_c_locale_env(),
        )
        data = json.loads(res.stdout)
        models = data.get("models", []) if isinstance(data, dict) else []
        if not isinstance(models, list):
            return []
        models = [m for m in models if isinstance(m, dict) and "model" in m]
        models.sort(key=lambda x: (not x.get("installed", False), x["model"]))
        return models
    except Exception as e:
        logging.error(f"Error listing models: {e}")
        return []


def _iter_flm_serve_procs(model_name: Optional[str] = None):
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            if len(cmdline) < 2:
                continue
            exe = os.path.basename(cmdline[0])
            if exe != "flm" or cmdline[1] != "serve":
                continue
            if model_name and model_name not in cmdline[2:]:
                continue
            yield proc
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue


def is_model_in_memory(
    server_process: Optional[subprocess.Popen],
    model_name: Optional[str] = None,
) -> bool:
    if server_process and server_process.poll() is None:
        return True

    try:
        for _ in _iter_flm_serve_procs(model_name):
            return True
        return False
    except Exception as e:
        logging.error(f"Error checking flm serve processes: {e}")
        return False


def is_port_open(port: int = 52625) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            return True
    except Exception:
        return False


def is_server_ready(model_name: str, port: int = 52625, server_process=None) -> bool:
    if server_process and server_process.poll() is None:
        return is_port_open(port)
    return is_model_in_memory(None, model_name) and is_port_open(port)


def stop_server_process(proc: Optional[subprocess.Popen], timeout: float = 2.0) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
    except Exception as e:
        logging.error(f"Error stopping server process: {e}")


def kill_existing_servers(port: int = 52625, exclude_pid: Optional[int] = None) -> None:
    """Terminate leftover flm serve instances using our default port."""
    for proc in list(_iter_flm_serve_procs()):
        try:
            if exclude_pid is not None and proc.pid == exclude_pid:
                continue
            cmdline = proc.info.get("cmdline") or []
            # Skip servers explicitly bound to a different custom port
            custom_port = None
            for idx, arg in enumerate(cmdline):
                if arg in ("-p", "--port") and idx + 1 < len(cmdline):
                    custom_port = cmdline[idx + 1]
                    break
                if arg.startswith("--port="):
                    custom_port = arg.split("=", 1)[1]
                    break
            if custom_port is not None and str(custom_port) != str(port):
                continue

            proc.terminate()
            try:
                proc.wait(timeout=2)
            except psutil.TimeoutExpired:
                proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        except Exception as e:
            logging.error(f"Error stopping existing flm server: {e}")


def has_sufficient_ram(required_gb: float = 4.0) -> bool:
    try:
        mem = psutil.virtual_memory()
        available_gb = mem.available / (1024 ** 3)
        return available_gb >= required_gb
    except Exception as e:
        logging.error(f"RAM evaluation failed: {e}")
        return True


def get_last_server_error() -> Optional[str]:
    """Return the most recent error line from server.log for the latest server start."""
    log_path = os.path.expanduser("~/.config/flm/server.log")
    if not os.path.exists(log_path):
        return None
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-40:]
        # Only inspect lines after the latest "--- Starting ..." marker
        for idx in range(len(lines) - 1, -1, -1):
            if lines[idx].startswith("--- Starting "):
                lines = lines[idx + 1 :]
                break
        for line in reversed(lines):
            stripped = line.strip()
            if not stripped:
                continue
            lower = stripped.lower()
            if "error:" in lower or "undefined symbol" in lower or "failed" in lower:
                return stripped
    except Exception:
        pass
    return None


def _prepare_server_log() -> str:
    log_dir = os.path.expanduser("~/.config/flm")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "server.log")
    try:
        if os.path.exists(log_path) and os.path.getsize(log_path) > MAX_LOG_BYTES:
            os.replace(log_path, f"{log_path}.old")
    except Exception as e:
        logging.debug(f"Could not rotate server.log: {e}")
    return log_path


def start_flm_serve(
    model: str,
    current_server_process: Optional[subprocess.Popen],
    pmode: str = "performance",
    ctx_len: int = 8192,
) -> subprocess.Popen:
    old_pid = None
    if current_server_process:
        old_pid = current_server_process.pid
        threading.Thread(
            target=stop_server_process,
            args=(current_server_process,),
            daemon=True,
        ).start()

    # Clear any leftover server bound to our default port before spawning
    kill_existing_servers(exclude_pid=old_pid)

    log_file = subprocess.DEVNULL
    try:
        log_path = _prepare_server_log()
        f = open(log_path, "a", encoding="utf-8")
        f.write(f"\n--- Starting {model} at {time.ctime()} ---\n")
        f.flush()
        log_file = f
    except Exception:
        pass

    cmd = ["flm", "serve", model]
    if pmode:
        cmd.extend(["--pmode", pmode])
    if ctx_len and ctx_len > 0:
        cmd.extend(["--ctx-len", str(ctx_len)])

    try:
        proc = subprocess.Popen(cmd, stdout=log_file, stderr=log_file)
    finally:
        if log_file != subprocess.DEVNULL:
            log_file.close()

    return proc
