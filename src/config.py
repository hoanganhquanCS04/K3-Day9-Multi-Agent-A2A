"""Central configuration.

README §9.4: the model name must live in source code (not in `.env`) so it can
be graded. Only the API key / base URL come from the environment.
README §9.1: every agent must use a model with <= 10B parameters.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")

# --------------------------------------------------------------------------
# Model  (hard-coded on purpose — README §9.4)
# --------------------------------------------------------------------------
MODEL_NAME = "gpt-4o-mini"
MODEL_PROVIDER = "yescale (OpenAI-compatible proxy)"

# OpenAI has never published a parameter count for gpt-4o-mini. Reporting a
# number here would be a guess, so `metadata.json` carries the note instead.
MODEL_PARAM_SIZE = "undisclosed"
MODEL_PARAM_SIZE_NOTE = (
    "OpenAI does not publish a parameter count for gpt-4o-mini; "
    "third-party estimates put it near 8B but this is unconfirmed."
)

DEFAULT_BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

# LLM_* wins when set; otherwise fall back to the OPENAI_* pair already in .env.
LLM_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY", "")
LLM_BASE_URL = (
    os.getenv("LLM_BASE_URL")
    or os.getenv("OPENAI_BASE_URL")
    or DEFAULT_BASE_URLS.get(MODEL_PROVIDER, "")
)

LLM_TEMPERATURE = 0.0
LLM_MAX_TOKENS = 400
LLM_TIMEOUT_S = 45.0
LLM_MAX_RETRIES = 3

# `run_all.py` degrades to the deterministic pipeline when no key is present,
# so a missing key costs the LLM commentary but never the 50 outputs.
LLM_ENABLED = bool(LLM_API_KEY)

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
DATA_DIR = ROOT / "data"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
LOG_DIR = ROOT / "logging"
TRACE_PATH = LOG_DIR / "trace.jsonl"
METADATA_PATH = LOG_DIR / "metadata.json"

POLICY_VERSION = "EC_POLICY_V1"

# --------------------------------------------------------------------------
# Output caps (README §6)
# --------------------------------------------------------------------------
MAX_ENTITY_IDS = 5
MAX_EVIDENCE = 10
MAX_CAUSES = 3
MAX_PARTIES = 3
MAX_ACTIONS = 5

# Split-payment reconciliation tolerance (README §4)
PAYMENT_TOLERANCE_BRL = 0.10

# --------------------------------------------------------------------------
# Least-privilege access matrix (architecture.md §"quyền truy cập")
#
#   agent -> {table: allowed columns}   ("*" = every column of that table)
#
# `RestrictedDataset` in src/data/loader.py enforces this at read time: an
# agent asking for a table it does not own raises AccessDenied, and rows are
# projected down to the allowed columns before they are handed over.
# --------------------------------------------------------------------------
ACCESS_MATRIX: dict[str, dict[str, frozenset[str] | str]] = {
    "coordinator": {
        "orders": frozenset({"order_id", "order_status"}),
    },
    "order_seller_agent": {
        "orders": "*",
        "order_items": "*",
        "sellers": "*",
        "products": "*",
    },
    "payment_agent": {
        "order_items": frozenset({"order_id", "order_item_id", "price", "freight_value"}),
        "order_payments": "*",
    },
    "delivery_agent": {
        "orders": "*",
        "order_items": frozenset(
            {"order_id", "order_item_id", "seller_id", "shipping_limit_date"}
        ),
    },
    # Policy agent is intentionally blind to raw CSV: it only reads the three
    # domain findings. That is what makes the handoff meaningful.
    "policy_agent": {},
    # Verifier may read everything, but read-only, purely to prove that every
    # emitted ID really exists.
    "verifier_agent": {
        "orders": "*",
        "order_items": "*",
        "order_payments": "*",
        "sellers": "*",
        "products": "*",
    },
}
