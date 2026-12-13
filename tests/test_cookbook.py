"""Exercise the documented recipes in one fresh session."""

import re
import subprocess
import sys
from pathlib import Path

from common_analysis import synthetic


def test_cookbook(tmp_path):
    synthetic.adapt(synthetic.parse(tmp_path)).write(tmp_path / "processed")
    page = Path(__file__).parents[1] / "docs/examples/cookbook.md"
    blocks = re.findall(r"^```python\n(.*?)^```", page.read_text(), re.M | re.S)
    subprocess.run([sys.executable, "-c", "\n".join(blocks)], cwd=tmp_path, check=True)
    assert (tmp_path / "steel-density.csv").read_text().splitlines()[1:] == [
        '0.1,"steel",7799',
        '0.35,"steel",7797.125',
    ]
