"""Run app.py on the SYNTHETIC fixture (tests/fixtures/bundle_sample.json) with the test-only plan shim.

DEMO_MODE=1 .venv/bin/streamlit run checkpoints/G3/run_synthetic.py --server.headless true
"""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests import app_fakes  # noqa: E402

app_fakes.install()
runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
