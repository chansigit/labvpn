"""Bootstrap from a public GitHub Release, or update an existing labvpn install."""
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

RELEASES = "https://github.com/chansigit/labvpn/releases"
ARCHIVE = "labvpn-linux-x86_64.tar.gz"
DEST = Path.home() / ".local/opt/labvpn-v2"


def version(text):
    parts = text.split(".") if isinstance(text, str) else []
    if len(parts) != 3 or any(not re.fullmatch(r"0|[1-9][0-9]{0,8}", part) for part in parts):
        sys.exit("Invalid labvpn release version.")
    return tuple(map(int, parts))


def download(asset, target):
    subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "10",
                    "--max-time", "60", "--max-filesize", "8388608", "-o", str(target),
                    RELEASES + "/" + asset], check=True)


def unpack(archive, folder, expected):
    # Only ordinary top-level files. Never extract links, paths, or tar permissions.
    remaining = 16 * 1024 * 1024
    with tarfile.open(archive, "r:gz") as package:
        for item in package:
            remaining -= item.size
            if (not item.isfile() or item.size < 0 or remaining < 0
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", item.name)):
                sys.exit("Invalid labvpn package entry.")
            with (folder / item.name).open("xb") as out:
                out.write(package.extractfile(item).read())
    if (folder / "VERSION").read_text().strip() != expected:
        sys.exit("Version mismatch in labvpn package.")


def main(args):
    if args not in ([], ["--check"], ["--update"]):
        sys.exit("Usage: labvpn update [--check]")
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        sys.exit("Run on x86_64 Linux.")
    os.umask(0o077)
    installed = DEST / "VERSION"
    current = installed.read_text().strip() if args or installed.exists() else None
    with tempfile.TemporaryDirectory(prefix="labvpn-") as tmp:
        folder = Path(tmp)
        manifest = folder / "latest.json"
        download("latest/download/latest.json", manifest)
        info = json.loads(manifest.read_bytes())
        if not isinstance(info, dict):
            sys.exit("Invalid labvpn release metadata.")
        latest, digest = info.get("version"), info.get("sha256")
        target = version(latest)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            sys.exit("Invalid labvpn release SHA-256.")
        if current is not None and version(current) > target:
            print("Installed labvpn %s is newer than %s. Keeping it." % (current, latest))
            return
        if args and current == latest:
            print("labvpn %s is up to date." % current)
            return
        if args:
            print("labvpn %s -> %s" % (current, latest), flush=True)
        if args == ["--check"]:
            return
        print("Downloading labvpn %s..." % latest, flush=True)
        archive = folder / ARCHIVE
        # Pin the asset to the version we checked even if 'latest' changes mid-download.
        download("download/v%s/%s" % (latest, ARCHIVE), archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            sys.exit("labvpn SHA-256 mismatch. Installation cancelled.")
        unpack(archive, folder, latest)
        subprocess.run([sys.executable, "-I", str(folder / "install.py")], check=True)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except subprocess.CalledProcessError as exc:
        sys.exit("labvpn: %s failed (exit %d)." % (Path(exc.cmd[0]).name, exc.returncode))
    except (OSError, ValueError, tarfile.TarError, EOFError) as exc:
        sys.exit("labvpn: " + str(exc))
