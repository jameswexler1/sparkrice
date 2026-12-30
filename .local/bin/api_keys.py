"""Read environment variables with a private file fallback. Parse NAME=value as data, never shell code."""
import os
from pathlib import Path
import re
import stat

KEYFILE = Path.home() / ".config/secrets/api-keys"


def get_key(name):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        raise SystemExit("Invalid key name")
    if os.environ.get(name):
        return os.environ[name]
    try:
        folder = KEYFILE.parent.lstat()
        if (not stat.S_ISDIR(folder.st_mode) or folder.st_uid != os.getuid()
                or folder.st_mode & 0o077):
            raise SystemExit("Expected a private ~/.config/secrets directory (chmod 700)")
        fd = os.open(KEYFILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as f:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077):
                raise SystemExit("Expected a private ~/.config/secrets/api-keys file (chmod 600)")
            for line in f:
                k, sep, value = line.strip().partition("=")
                if sep and k == name:
                    return value.strip()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        raise SystemExit("Cannot read ~/.config/secrets/api-keys") from None
    return None


def required(name):
    value = get_key(name)
    if not value:
        raise SystemExit(f"Missing {name}. Set it in ~/.config/secrets/api-keys or the environment.")
    return value
