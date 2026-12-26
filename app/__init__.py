"""XENIO — the interface, voice, safety and orchestration layer around Hermes Agent."""

import os

__version__ = "0.2.0"

if os.name == "nt":  # every file that XENIO saves goes through this: see app/host.py
    from app import host

    os.replace = host.patient(os.replace)
