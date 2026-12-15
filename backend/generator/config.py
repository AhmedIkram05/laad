"""Configuration for continuous log generator."""

import logging
import os

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        return int(raw)
    except ValueError:
        log.warning("Invalid %s=%r; falling back to %s", name, raw, default)
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default))
    try:
        return float(raw)
    except ValueError:
        log.warning("Invalid %s=%r; falling back to %s", name, raw, default)
        return default


# Generator tuning
TICK_SECONDS = _env_int("TICK_SECONDS", 1)
BACKFILL_MINUTES = _env_int("BACKFILL_MINUTES", 60)
ANOMALY_PROB = _env_float("ANOMALY_PROB", 0.002)
GENERATOR_SEED = os.getenv("GENERATOR_SEED", "")

# Fleet configuration
ATMS = [f"ATM-GB-{str(i).zfill(4)}" for i in range(1, 11)]
SERVERS = [f"ATM-SERVER-{str(i).zfill(3)}" for i in range(1, 4)]
ALL_ENTITIES = ATMS + SERVERS
ATM_LOCATIONS = {atm: f"LOC-{str(i).zfill(3)}" for i, atm in enumerate(ATMS, 1)}
POD_NAME = "terminal-handler-pod-0"
OS_VERSION = "Windows-Server-2019"
