import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
# Local engine checkout, so tests run before either package is installed.
ENGINE_SRC = ROOT.parent / "tenderguard-cn" / "src"
if ENGINE_SRC.is_dir():
    sys.path.insert(0, str(ENGINE_SRC))
