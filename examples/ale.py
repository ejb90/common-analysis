"""Read sparse ALE observations and a separate problem description."""

from csv import DictReader
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.dataset as ds

import common_analysis as ca


def read_mass(folder: Path) -> ca.Run:
    options = csv.ConvertOptions(
        column_types={"region": pa.string(), "material": pa.string()}
    )
    table = csv.read_csv(folder / "mass.csv", convert_options=options)
    history = ca.read_history(ds.dataset(table), Path(__file__).with_suffix(".toml"))
    return ca.Run({"mass_history": history})


def read_problem(folder: Path) -> ca.Catalogue:
    with (folder / "materials.csv").open(newline="") as stream:
        materials = [
            ca.Entity(
                row["id"],
                row["name"],
                properties={"density_kg_m3": float(row["density"])},
            )
            for row in DictReader(stream)
        ]
    with (folder / "regions.csv").open(newline="") as stream:
        regions = [ca.Entity(row["id"], row["name"]) for row in DictReader(stream)]
    with (folder / "links.csv").open(newline="") as stream:
        links = [(row["region"], row["material"]) for row in DictReader(stream)]
    return ca.Catalogue(materials=materials, regions=regions, connections=links)


def example(folder: Path) -> ca.Run:
    (folder / "materials.csv").write_text("id,name,density\n1,GAS,1.2\n2,Water,998\n")
    (folder / "regions.csv").write_text("id,name\n10,Inlet\n20,R20\n")
    (folder / "links.csv").write_text("region,material\n10,1\n10,2\n20,1\n")
    (folder / "mass.csv").write_text(
        "time,region,material,mass\n"
        "0.0,10,1,3.0\n0.0,10,2,5.0\n0.0,20,1,0.0\n"
        "1.0,10,1,2.0\n1.0,20,1,1.0\n"
    )
    return ca.read(
        folder,
        readers=[read_mass, read_problem],
        overrides=Path(__file__).with_name("problem.toml"),
    )


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        example(root).write(root / "saved")
        run = ca.open(root / "saved")
        history = run["mass_history"]
        assert isinstance(history, ca.Dataset)
        print("Declared", run.connections)
        print("Regions for air", run.regions_for("Air"))
        print("Materials at inlet", run.materials_in("Inlet"))
        print("Recorded at t=1", history.connections(time=1.0))
        print(
            history["mass"].sel(material="Air", region="Outlet").to_arrow().to_pylist()
        )
