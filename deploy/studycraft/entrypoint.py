"""Prepare a root-owned cloud volume, then run the server as an ordinary user."""

import os
import pwd
import sys
from pathlib import Path

if os.geteuid() == 0:
    account = pwd.getpwnam("studycraft")
    # Only this dedicated mount may be initialized with elevated permissions.
    data_dir = Path(os.environ.get("STUDYCRAFT_DATA_DIR", "/var/data/studycraft"))
    if data_dir != Path("/var/data/studycraft") or data_dir.is_symlink():
        raise SystemExit("Root startup requires /var/data/studycraft as the data directory")
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chown(data_dir, account.pw_uid, account.pw_gid)
    os.setgroups([])
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)
    os.environ["HOME"] = account.pw_dir

os.execv(sys.executable, [sys.executable, "-m", "nanobot", "gateway", "--builder"])
