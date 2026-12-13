"""Exercise the installed command line against a real saved run."""

from click.testing import CliRunner

from common_analysis import synthetic
from common_analysis.cli_commands import cli


def test_inspect_saved_run(tmp_path):
    run = synthetic.adapt(synthetic.parse(tmp_path))
    run.write(tmp_path / "run")
    result = CliRunner().invoke(cli, ["inspect", str(tmp_path / "run")])
    assert result.exit_code == 0, result.output
    assert "density" in result.output
    assert "kg/m^3" in result.output
    assert "run_001" in result.output
