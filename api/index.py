import sys
from pathlib import Path

# Add project root to sys.path for Vercel serverless execution
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from entitynexus.backend.app import app

# Vercel looks for 'app' or 'handler'
handler = app
