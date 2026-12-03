"""Sandbox backends for shell command execution.

To add a new backend, implement a function with the signature:
    _wrap_<name>(command: str, workspace: str, cwd: str) -> str
and register it in _BACKENDS below.
"""

import shlex
from pathlib import Path

from nanobot.config.paths import get_media_dir


def _bwrap_command(
    command: str,
    workspace: str,
    cwd: str,
    *,
    expose_shared_media: bool,
) -> str:
    """Wrap command in a bubblewrap sandbox (requires bwrap in container).

    Only the workspace is bind-mounted read-write; its parent dir (which holds
    config.json) is hidden behind a fresh tmpfs.  The media directory is
    bind-mounted read-only so exec commands can read uploaded attachments.
    """
    ws = Path(workspace).resolve()
    media = get_media_dir().resolve() if expose_shared_media else None

    try:
        sandbox_cwd = str(ws / Path(cwd).resolve().relative_to(ws))
    except ValueError:
        sandbox_cwd = str(ws)

    required = ["/usr"]
    optional = [
        "/bin",
        "/lib",
        "/lib64",
        "/etc/alternatives",
        "/etc/ssl/certs",
        "/etc/resolv.conf",
        "/etc/ld.so.cache",
    ]

    args = ["bwrap", "--new-session", "--die-with-parent", "--setenv", "HOME", str(ws)]
    for p in required:
        args += ["--ro-bind", p, p]
    for p in optional:
        args += ["--ro-bind-try", p, p]
    args += [
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--tmpfs", str(ws.parent),        # mask config dir
        "--dir", str(ws),                 # recreate workspace mount point
        "--bind", str(ws), str(ws),
        "--chdir", sandbox_cwd,
        "--", "sh", "-c", command,
    ]
    if media is not None:
        insert_at = args.index("--chdir")
        args[insert_at:insert_at] = [
            "--ro-bind-try",
            str(media),
            str(media),
        ]
    return shlex.join(args)


def _bwrap(command: str, workspace: str, cwd: str) -> str:
    """Bubblewrap with legacy read-only access to the shared media root."""

    return _bwrap_command(
        command,
        workspace,
        cwd,
        expose_shared_media=True,
    )


def _bwrap_private(command: str, workspace: str, cwd: str) -> str:
    """Bubblewrap for a device workspace without shared-instance media."""

    return _bwrap_command(
        command,
        workspace,
        cwd,
        expose_shared_media=False,
    )


_BACKENDS = {"bwrap": _bwrap, "bwrap-private": _bwrap_private}


def wrap_command(sandbox: str, command: str, workspace: str, cwd: str) -> str:
    """Wrap *command* using the named sandbox backend."""
    if backend := _BACKENDS.get(sandbox):
        return backend(command, workspace, cwd)
    raise ValueError(f"Unknown sandbox backend {sandbox!r}. Available: {list(_BACKENDS)}")
