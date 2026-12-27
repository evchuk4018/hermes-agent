import os
import stat

import pytest

from hermes_cli.stalker_private_storage import private_sqlite_path
from hermes_cli.stalker_permissions import ApprovalLedger
from gateway.stalker_native_admission import AdmissionDenied, NativeAdmission


def test_private_database_normal_creation_and_preserves_content(tmp_path):
    path = tmp_path / "private" / "db"
    assert private_sqlite_path(path) == path
    path.write_bytes(b"fixture")
    assert private_sqlite_path(path).read_bytes() == b"fixture"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission policy")
def test_insecure_permissions_refused_without_changing_file(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o755)
    path = directory / "db"
    with pytest.raises(PermissionError):
        private_sqlite_path(path)
    assert not path.exists()
    directory.chmod(0o700)
    path.write_bytes(b"fixture")
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        ApprovalLedger(path)
    with pytest.raises(AdmissionDenied):
        NativeAdmission(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert path.read_bytes() == b"fixture"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file type policy")
def test_symlink_hardlink_fifo_and_directory_paths_refused(tmp_path):
    dir = tmp_path / "private"
    dir.mkdir(mode=0o700)
    original = dir / "target"
    original.write_bytes(b"fixture")
    original.chmod(0o600)
    (dir / "symlink").symlink_to(original)
    (tmp_path / "alias").symlink_to(dir, target_is_directory=True)
    os.link(original, dir / "hardlink")
    os.mkfifo(dir / "fifo", 0o600)
    (dir / "directory").mkdir(mode=0o700)
    for path in (dir / "symlink", tmp_path / "alias" / "new.db", dir / "hardlink",
                 dir / "fifo", dir / "directory"):
        with pytest.raises(PermissionError):
            private_sqlite_path(path)
    assert original.read_bytes() == b"fixture"
    assert not (dir / "new.db").exists()
