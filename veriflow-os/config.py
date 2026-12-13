import os
from pathlib import Path

IS_VERCEL = bool(os.environ.get("VERCEL"))

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RUNTIME_DIR = Path("/tmp/veriflow_runtime") if IS_VERCEL else DATA_DIR
DB_DIR = RUNTIME_DIR
EXPORT_DIR = (RUNTIME_DIR / "exports") if IS_VERCEL else (DATA_DIR / "exports")
REPORTS_DIR = BASE_DIR / "reports"
MACRO_ENGINE_DIR = Path("/Users/shashank/myenv/macro-risk-engine")

BASE_TRANSFER_LIMIT_USD = 250_000.0
