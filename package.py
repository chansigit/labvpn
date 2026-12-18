"""Build the four assets for the GitHub Release tagged v<VERSION>."""
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

from get import ARCHIVE, version
from install import FILES, SOURCE


def package(output):
    release = (SOURCE / "VERSION").read_text().strip()
    version(release)
    output.mkdir(exist_ok=True, parents=True)
    archive = output / ARCHIVE
    with tarfile.open(archive, "w:gz") as tar:
        for name in FILES:
            item = tarfile.TarInfo(name)
            item.size = (SOURCE / name).stat().st_size
            item.mode = 0o755 if name.startswith("labvpn") else 0o644
            with (SOURCE / name).open("rb") as src:
                tar.addfile(item, src)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / "latest.json").write_text(json.dumps({"version": release, "sha256": digest}) + "\n")
    (output / "SHA256SUMS").write_text("%s  %s\n" % (digest, ARCHIVE))
    shutil.copyfile(SOURCE / "get.py", output / "get.py")
    print("labvpn v%s packaged in %s" % (release, output))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 package.py OUTPUT_DIRECTORY")
    package(Path(sys.argv[1]))
