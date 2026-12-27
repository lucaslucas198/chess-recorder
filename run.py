"""Start Chess Recorder. The first run also installs what it needs."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "init"))

import setup  # noqa: E402  (init/setup.py)

if __name__ == "__main__":
    setup.main()
    sys.exit(subprocess.call([str(setup.PYTHON), "-m", "chess_recorder"], cwd=ROOT))
