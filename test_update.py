"""Exercise the installed update command with disposable files and an offline curl."""
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from get import ARCHIVE, RELEASES, version
from install import SOURCE
from package import package


def test_update():
    assert Path("/.dockerenv").exists() and os.getuid() != 0
    assert version("2.10.0") > version("2.9.99")
    release = (SOURCE / "VERSION").read_text().strip()
    home = Path.home()
    dest = home / ".local/opt/labvpn-v2"
    config = home / ".ssh/config"
    with tempfile.TemporaryDirectory() as tmp:
        lab = Path(tmp)
        package(lab)
        manifest = lab / "latest.json"
        archive = lab / ARCHIVE
        good_manifest, good_archive = manifest.read_bytes(), archive.read_bytes()
        curl = lab / "curl"
        log = lab / "log"
        curl.write_text("""#!/usr/bin/env python3
import sys, shutil
from pathlib import Path
base = Path(__file__).parent
with (base / "log").open("a") as log:
    print(sys.argv[-1], file=log)
source = base / sys.argv[-1].split("/")[-1]
if not source.is_file():
    sys.exit(22)
shutil.copyfile(source, sys.argv[sys.argv.index("-o")+1])
""")
        curl.chmod(0o700)
        env = dict(os.environ, PATH=str(lab) + ":" + os.environ["PATH"])

        def run(*args, success=True, stdin=None):
            log.write_text("")
            result = subprocess.run(args, input=stdin, env=env, capture_output=True, timeout=15)
            assert (result.returncode == 0) == success, (result.stdout, result.stderr)
            return result.stdout.decode() + result.stderr.decode()

        # Re-enable an installation after --remove using exactly the pipe-based bootstrap.
        run(sys.executable, "-I", stdin=(lab / "get.py").read_bytes())
        assert run("labvpn", "--version").strip() == "labvpn " + release
        assert "up to date" in run("labvpn", "update")
        assert log.read_text().splitlines() == [RELEASES + "/latest/download/latest.json"]
        current = dest / "VERSION"
        current.write_text("99.0.0\n")
        assert "newer" in run("labvpn", "update")
        assert current.read_text().strip() == "99.0.0"
        current.write_text("2.0.99\n")
        assert release in run("labvpn", "update", "--check")
        assert len(log.read_text().splitlines()) == 1
        print("PASS: bootstrap, version ordering, check-only, no reinstall or downgrade")

        def snapshot():
            return {p: p.read_bytes() for p in [*dest.iterdir(), config]}

        before = snapshot()
        archive.unlink()
        assert "curl failed" in run("labvpn", "update", success=False)
        archive.write_bytes(good_archive[:42])
        assert "SHA-256 mismatch" in run("labvpn", "update", success=False)
        manifest.write_text('{"version":"../unexpected"}')
        assert "Invalid labvpn release version" in run("labvpn", "update", success=False)
        with tarfile.open(archive, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("../outside"))
        manifest.write_text(json.dumps({"version": release, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}))
        assert "Invalid labvpn package" in run("labvpn", "update", success=False)
        manifest.write_bytes(good_manifest)
        archive.write_bytes(good_archive)
        with open("/tmp/labvpn-%d/lock" % os.getuid(), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert "busy" in run("labvpn", "update", success=False)
        assert snapshot() == before
        print("PASS: download and checksum failures, invalid metadata and paths, active session protection")

        assert "Installed labvpn " + release in run("labvpn", "update")
        assert log.read_text().splitlines()[-1] == RELEASES + "/download/v%s/%s" % (release, ARCHIVE)
        assert run("labvpn", "--version").strip() == "labvpn " + release
        assert config.read_bytes() == before[config]
        print("PASS: pinned release upgrade, SSH config preserved")


if __name__ == "__main__":
    test_update()
