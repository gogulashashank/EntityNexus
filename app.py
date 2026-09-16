import os
import sys
from pathlib import Path

# Add entitynexus to sys.path so it can be imported cleanly
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Import the actual FastAPI instance from entitynexus
from entitynexus.backend.app import app
