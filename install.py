"""Install into the current user's home. No root access or network login."""
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
SSH = HOME / ".ssh"
CONFIG = SSH / "config"
DEST = HOME / ".local/opt/labvpn-v2"
BIN = HOME / ".local/bin/labvpn"
BEGIN = "# BEGIN labvpn managed block\n"
END = "# END labvpn managed block\n"
# Append so that explicit ProxyCommand / ProxyJump settings retain precedence.
# Exclude single quotes before expanding %h inside single-quoted shell arguments.
BLOCK = BEGIN + """Match host "*,!*'*,!localhost,!localhost.localdomain,!127.*,!::1,!sherlock,!sherlock.stanford.edu,!*.sherlock.stanford.edu" exec "test -S /tmp/labvpn-%i/ssh.sock && ~/.local/opt/labvpn-v2/labvpn-ssh active '%h'"
    ProxyCommand ~/.local/opt/labvpn-v2/labvpn-ssh connect '%h' '%p'
    ControlPath none
    ForwardAgent no
""" + END


def replace(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        stage = Path(f.name)
        f.write(data)
        os.fchmod(f.fileno(), mode)
    try:
        os.replace(stage, path)
    finally:
        if stage.exists():
            stage.unlink()


def install(remove):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        sys.exit("Run on x86_64 Linux.")
    os.umask(0o077)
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
    # Validate the new configuration before replacing any v2.0.0 helpers.
    if old != data.encode():
        SSH.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=SSH) as stage:
            stage.write(data.encode())
            stage.flush()
            subprocess.run(["ssh", "-T", "-F", stage.name, "-G", "example.invalid"],
                           check=True, stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    if not remove:
        names = ["labvpn-ssh", "labvpn-unix", "labvpn", "install.py", "NOTICES.txt", "README.md"]
        files = {name: Path(__file__).resolve().with_name(name).read_bytes() for name in names}
        DEST.mkdir(parents=True, mode=0o700, exist_ok=True)
        if DEST.stat().st_uid != os.getuid():
            sys.exit("Unexpected owner for installation directory.")
        DEST.chmod(0o700)
        for name, content in files.items():
            replace(DEST / name, content, 0o700 if name.startswith("labvpn") else 0o600)
        BIN.parent.mkdir(parents=True, exist_ok=True)
        if not BIN.is_symlink():
            BIN.symlink_to(DEST / "labvpn")
    if old != data.encode():
        if CONFIG.exists():
            with tempfile.NamedTemporaryFile(prefix="config.before-labvpn-", dir=SSH, delete=False) as f:
                f.write(old)
                print("SSH config backup:", f.name)
        replace(CONFIG, data.encode(), 0o600)
    if remove:
        if BIN.is_symlink() and BIN.resolve() == DEST / "labvpn":
            BIN.unlink()
        print("SSH integration removed. Installed files retained in", DEST)
    else:
        print("Installed labvpn 2.0.1. Run labvpn up, then use ssh in another window on the same node.")
        if str(BIN.parent) not in os.getenv("PATH", "").split(":"):
            print('Add to your shell: export PATH="$HOME/.local/bin:$PATH"')


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--remove"]):
        sys.exit("Usage: python3 install.py [--remove]")
    install(bool(sys.argv[1:]))
