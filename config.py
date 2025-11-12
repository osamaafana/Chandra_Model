import os
import pathlib
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
        
API = "https://www.datalab.to/api/v1/marker"
KEY = os.environ["DATALAB_API_KEY"]
IN_DIR = pathlib.Path("data/Input/Books")
OUT_DIR = pathlib.Path("data/Output/Markdown")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Tune concurrency: 3–5 in flight is safe on a laptop and under API caps
MAX_IN_FLIGHT = 4
POLL_SEC = 2
