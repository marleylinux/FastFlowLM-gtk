#!/usr/bin/env python3
import sys

import init_gi  # noqa: F401
from gi.events import GLibEventLoopPolicy
from gi.repository import GLib
from main import FlmChatApp

GLib.set_prgname("com.marley.FastFlowLM-gtk")
GLib.set_application_name("FastFlowLM-gtk")

if __name__ == "__main__":
    with GLibEventLoopPolicy():
        app = FlmChatApp()
        sys.exit(app.run(sys.argv))
