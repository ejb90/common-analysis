from pathlib import Path

import pytest

import common_analysis as ca
from common_analysis import storage, synthetic


@pytest.fixture
def run(tmp_path):
    run = synthetic.adapt(synthetic.parse(tmp_path))
    run.write(tmp_path / "old")
    return run


def test_replace(tmp_path, run):
    path = tmp_path / "old"
    ca.Run(run.history, {"new": True}).write(path, force=True)
    assert ca.open(path).metadata == {"new": True}
    assert list(tmp_path.iterdir()) == [path]


def test_refuse(tmp_path, run):
    old = tmp_path / "old"
    file = tmp_path / "file"
    file.write_text("keep")
    link = tmp_path / "link"
    link.symlink_to(old)
    broken = tmp_path / "broken"
    broken.symlink_to(tmp_path / "absent")
    folder = tmp_path / "folder"
    folder.mkdir()
    (old / "extra").write_text("keep")
    for target in [file, link, broken, folder, old]:
        with pytest.raises(FileExistsError):
            run.write(target, force=True)
    assert file.read_text() == (old / "extra").read_text() == "keep"
    assert link.is_symlink() and broken.is_symlink()


@pytest.mark.parametrize("failure", ["write", "validation", "rename", "rollback"])
def test_recovery(tmp_path, run, monkeypatch, failure):
    path = tmp_path / "old"
    rename = Path.rename

    def fail(*args):
        raise OSError("failure")

    def install(self, target):
        if "backup-" in self.name and failure != "rollback":
            return rename(self, target)
        fail()

    if failure == "write":
        monkeypatch.setattr(storage.pq, "write_table", fail)
    elif failure == "validation":
        monkeypatch.setattr(storage, "open_run", fail)
    else:
        monkeypatch.setattr(Path, "rename", install)
    with pytest.raises(
        OSError, match="Original run retained" if failure == "rollback" else "failure"
    ):
        ca.Run(run.history, {}).write(path, force=True)
    [original] = tmp_path.iterdir()
    assert (original == path) == (failure != "rollback")
    assert ca.open(original).metadata == run.metadata


def test_refuse_linked_contents(tmp_path, run):
    path = tmp_path / "old"
    sidecar = path / "metadata.json"
    saved = sidecar.rename(tmp_path / "saved.json")
    sidecar.symlink_to(saved)
    with pytest.raises(FileExistsError):
        run.write(path, force=True)
    assert sidecar.is_symlink()
    with pytest.raises(ca.StorageError, match="regular file"):
        ca.open(path)
    assert saved.read_bytes() == sidecar.read_bytes()
