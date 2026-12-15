"""PostgreSQL connection configuration loaded from environment variables.

This module centralises DB connection settings for the project.
"""

from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "localhost"),
    "port": int(os.getenv("POSTGRES_PORT", "5432")),
    "dbname": os.getenv("POSTGRES_DB", "atm_platform"),
    "user": os.getenv("POSTGRES_USER", "atm_user"),
    "password": os.getenv("POSTGRES_PASSWORD", ""),
    # API-26: bound connection attempts so a blackholed DB host fails fast
    # instead of hanging a worker; TCP keepalives surface dead peers.
    "connect_timeout": _int_env("DB_CONNECT_TIMEOUT", 5),
    "keepalives": 1,
    "keepalives_idle": _int_env("DB_KEEPALIVES_IDLE", 60),
    "keepalives_interval": _int_env("DB_KEEPALIVES_INTERVAL", 10),
    "keepalives_count": _int_env("DB_KEEPALIVES_COUNT", 5),
}
