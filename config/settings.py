import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")

provider_defaults = {
    "groq": {
        "api_key": "",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
    },
    "openai": {
        "api_key": "",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "huggingface": {
        "api_key": "",
        "base_url": "https://api-inference.huggingface.co/models",
        "model": "HuggingFaceH4/zephyr-7b-beta",
    },
    "local": {
        "api_key": "",
        "base_url": "",
        "model": "",
    },
}

defaults = provider_defaults.get(LLM_PROVIDER, provider_defaults["groq"])

LLM_API_KEY = os.getenv("LLM_API_KEY", defaults["api_key"])
LLM_BASE_URL = os.getenv("LLM_BASE_URL", defaults["base_url"])
LLM_MODEL = os.getenv("LLM_MODEL", defaults["model"])

PROJECTS_CSV = BASE_DIR / os.getenv("PROJECTS_CSV", "data/sample_projects.csv")
EXCEL_PASSWORD = os.getenv("EXCEL_PASSWORD", "")
OUTPUT_DIR = BASE_DIR / os.getenv("OUTPUT_DIR", "data/weekly_outputs")

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "30"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "1000"))

# ── Delivery ──
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")

SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")

# ── Cron ──
CRON_PROJECTS_CSV = os.getenv("CRON_PROJECTS_CSV", str(PROJECTS_CSV))

RULES = {
    "schedule_green_delay_pct": 5.0,
    "schedule_amber_delay_pct": 15.0,
    "budget_amber_threshold": 0.20,
    "budget_red_exhausted_pct": 0.90,
    "budget_red_work_pct": 0.70,
    "max_amber_categories_for_red": 2,
}
