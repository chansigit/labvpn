"""Install into the current user's home. No root access or network login."""
import fcntl
import os
import platform
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
FILES = ("labvpn-ssh", "labvpn-unix", "get.py", "labvpn", "install.py", "NOTICES.txt", "README.md", "VERSION")
HOME = Path.home()
SSH = HOME / ".ssh"
CONFIG = SSH / "config"
DEST = HOME / ".local/opt/labvpn-v2"
BIN = HOME / ".local/bin/labvpn"
BEGIN = "# BEGIN labvpn managed block\n"
END = "# END labvpn managed block\n"
# Append so that explicit ProxyCommand / ProxyJump settings retain precedence.
# Render the UID here: older OpenSSH clients reject %i in Match exec.
# Exclude single quotes before expanding %h inside single-quoted shell arguments.
BLOCK = BEGIN + f"""Match host "*,!*'*,!localhost,!localhost.localdomain,!127.*,!::1,!sherlock,!sherlock.stanford.edu,!*.sherlock.stanford.edu" exec "test -S /tmp/labvpn-{os.getuid()}/ssh.sock && ~/.local/opt/labvpn-v2/labvpn-ssh active '%h'"
    ProxyCommand ~/.local/opt/labvpn-v2/labvpn-ssh connect '%h' '%p'
    ControlPath none
    ForwardAgent no
""" + END


def install(remove):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        sys.exit("Run on x86_64 Linux.")
    os.umask(0o077)
    # Use the launcher lock even before the VPN is ready (e.g. during Duo).
    root = Path("/tmp/labvpn-%d" % os.getuid())
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700:
        sys.exit("Unsafe runtime directory: " + str(root))
    with (root / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("labvpn is busy. Run labvpn down (Ctrl+C for older versions) or wait for the installation.")
        apply_install(remove)


def apply_install(remove):
    if CONFIG.is_symlink() or DEST.is_symlink():
        sys.exit("Refusing to replace a symlinked SSH config or install directory.")
    old = CONFIG.read_bytes() if CONFIG.exists() else b""
    data = old.decode("utf-8")
    if BEGIN in data or END in data:
        if data.count(BEGIN) != 1 or data.count(END) != 1 or data.index(BEGIN) >= data.index(END):
            sys.exit("Invalid managed block. No change made.")
        data = data[:data.index(BEGIN)] + data[data.index(END)+len(END):]
    if not remove:
        if (BIN.is_symlink() and BIN.resolve() != DEST / "labvpn") or (BIN.exists() and not BIN.is_symlink()):
            sys.exit("An unrelated ~/.local/bin/labvpn already exists. No change made.")
        if data and not data.endswith("\n"):
            data += "\n"
        data += BLOCK
    new = data.encode()
    SSH.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SSH) as tmp:
        config = Path(tmp) / "config"
        if old != new:
            config.write_bytes(new)
            subprocess.run(["ssh", "-T", "-F", str(config), "-G", "example.invalid"],
                           check=True, stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            if CONFIG.exists():
                with tempfile.NamedTemporaryFile(prefix="config.before-labvpn-", dir=SSH, delete=False) as f:
                    f.write(old)
                    print("SSH config backup:", f.name)

        if not remove:
            DEST.mkdir(parents=True, mode=0o700, exist_ok=True)
            if DEST.stat().st_uid != os.getuid():
                sys.exit("Unexpected owner for installation directory.")
            DEST.chmod(0o700)
            BIN.parent.mkdir(parents=True, exist_ok=True)
            # A missing file or failed write must not leave a partial upgrade.
            # Commit VERSION last so an interrupted update can be retried.
            with tempfile.TemporaryDirectory(dir=DEST) as stage:
                stage = Path(stage)
                for name in FILES:
                    if (DEST / name).is_dir():
                        sys.exit("Unexpected directory: " + str(DEST / name))
                    (stage / name).write_bytes((SOURCE / name).read_bytes())
                    if name.startswith("labvpn"):
                        (stage / name).chmod(0o700)
                if not BIN.is_symlink():
                    BIN.symlink_to(DEST / "labvpn")
                for name in FILES:
                    if name != "VERSION":
                        os.replace(stage / name, DEST / name)
                if old != new:
                    os.replace(config, CONFIG)
                os.replace(stage / "VERSION", DEST / "VERSION")
        elif old != new:
            os.replace(config, CONFIG)
    if remove:
        if BIN.is_symlink() and BIN.resolve() == DEST / "labvpn":
            BIN.unlink()
        print("SSH integration removed. Installed files retained in", DEST)
    else:
        version = (DEST / "VERSION").read_text().strip()
        print("Installed labvpn %s. Run labvpn up, then use ssh in another window on the same node." % version)
        if str(BIN.parent) not in os.getenv("PATH", "").split(":"):
            print('Add to your shell: export PATH="$HOME/.local/bin:$PATH"')


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--remove"]):
        sys.exit("Usage: python3 install.py [--remove]")
    try:
        install(bool(sys.argv[1:]))
    except subprocess.CalledProcessError:
        sys.exit("SSH configuration check failed. Installation cancelled.")
    except OSError as exc:
        sys.exit("labvpn: " + str(exc))
