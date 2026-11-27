"""HTTP client factory with explicit CA-bundle support.

TLS verification is ALWAYS on. Some self-hosted / proxied environments install
a private CA that is not in certifi; set PLAYBOOK_CA_BUNDLE (or the standard
SSL_CERT_FILE) to that PEM file. Never use verify=False.
"""
from __future__ import annotations

import os
import ssl
from pathlib import Path

import httpx


def build_client(timeout: float = 30.0) -> httpx.Client:
    ca_file = os.environ.get("PLAYBOOK_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
    if ca_file and Path(ca_file).is_file():
        context = ssl.create_default_context(cafile=ca_file)
        return httpx.Client(timeout=timeout, verify=context)
    return httpx.Client(timeout=timeout)  # verify=True (default)
