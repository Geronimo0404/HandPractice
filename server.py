"""Compatibility entry point; start.cmd is unchanged."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "backend"))
from service import PracticeService
from shared.local_http import serve

if __name__ == "__main__":
    serve(PracticeService(), int(sys.argv[1]) if len(sys.argv)>1 else 0,
          open_browser=len(sys.argv)==1)
