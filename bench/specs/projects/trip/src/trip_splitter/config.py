# src/trip_splitter/config.py
from __future__ import annotations

import os
from typing import Any, Dict


def get_config(st_secrets=None) -> Dict[str, Any]:
    """
    Load config from Streamlit secrets, environment variables, or a mapping.

    Supported formats in secrets.toml:

    1) Nested (recommended on Streamlit Cloud):

       [mongo]
       uri = "mongodb+srv://user:pass@cluster.mongodb.net/"
       db_name = "Trips"

    2) Flat (also supported):

       mongo_uri = "mongodb+srv://user:pass@cluster.mongodb.net/"
       mongo_db_name = "Trips"

    Also supports environment variables:
       MONGO_URI or MONGODB_URI
       MONGO_DB_NAME (optional, defaults to "Trips")
    """
    sec: Dict[str, Any] = {}
    if st_secrets is not None:
        try:
            # st_secrets may be a Streamlit Secrets object or dict.
            # Accessing or converting to dict triggers secrets loading which may raise exceptions
            # if no secrets file exists.
            sec = dict(st_secrets)
        except Exception:
            sec = {}

    cfg: Dict[str, Any] = {"mongo": {"uri": "", "db_name": "Trips"}}

    # Preferred nested structure: [mongo]
    if "mongo" in sec and isinstance(sec["mongo"], (dict, type(sec))):
        mongo_sec = sec["mongo"]
        if "uri" in mongo_sec and mongo_sec["uri"]:
            cfg["mongo"]["uri"] = str(mongo_sec["uri"]).strip()
        if "db_name" in mongo_sec and mongo_sec["db_name"]:
            cfg["mongo"]["db_name"] = str(mongo_sec["db_name"]).strip()

    # Also support flat keys in secrets
    if "mongo_uri" in sec and sec["mongo_uri"]:
        cfg["mongo"]["uri"] = str(sec["mongo_uri"]).strip()
    if "mongo_db_name" in sec and sec["mongo_db_name"]:
        cfg["mongo"]["db_name"] = str(sec["mongo_db_name"]).strip()

    # Also support environment variables fallback
    if not cfg["mongo"]["uri"]:
        env_uri = os.environ.get("MONGO_URI", "") or os.environ.get("MONGODB_URI", "")
        if env_uri:
            cfg["mongo"]["uri"] = env_uri.strip()
    if os.environ.get("MONGO_DB_NAME"):
        cfg["mongo"]["db_name"] = os.environ["MONGO_DB_NAME"].strip()

    if not cfg["mongo"]["uri"]:
        raise RuntimeError(
            "MongoDB URI not found in Streamlit secrets or environment variables. "
            "Expected either [mongo].uri or mongo_uri in .streamlit/secrets.toml, "
            "or the MONGO_URI environment variable."
        )

    return cfg
