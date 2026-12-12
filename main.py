"""Run the synthetic example in a fresh destination directory."""

import argparse
from pathlib import Path

import common_analysis
from common_analysis import synthetic


def steel(run: common_analysis.Run) -> common_analysis.Quantity:
    return run["material_history"]["density"].sel(material="steel")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path, nargs="?", default=Path("processed"))
    cli.add_argument(
        "--force", action="store_true", help="Replace an existing processed run"
    )
    args = cli.parse_args()
    reader = common_analysis.LegacyReader(
        parser=synthetic.parse, adapter=synthetic.adapt
    )
    run = common_analysis.read("unused", reader=reader)
    original = steel(run)
    run.write(args.destination, format="parquet", force=args.force)
    restored = steel(common_analysis.open(args.destination))
    result = restored.to_arrow()
    assert result.equals(original.to_arrow()) and restored.units == original.units
    print(f"Steel density ({restored.units})")
    print(result.sort_by("time"))


if __name__ == "__main__":
    main()
