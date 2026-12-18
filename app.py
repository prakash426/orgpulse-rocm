"""Streamlit entry point. Run: .venv/bin/streamlit run app.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orgpulse.ui.dashboard import main

if __name__ == "__main__":
    main()
