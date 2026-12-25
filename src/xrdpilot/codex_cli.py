"""Use the installed CLI, with a private login per OS user, outside all projects."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def executable():
    name = shutil.which("codex")
    if not name:
        raise RuntimeError("未找到 Codex CLI。请安装后从同一终端启动 XRDpilot。")
    return str(Path(name).absolute())


def profile():
    return Path.home() / ".xrdpilot" / "codex"


def _command(*args):
    binary = executable()
    folder = profile()
    for path in (folder.parent, folder):
        if path.is_symlink():
            raise RuntimeError("XRDpilot 登录目录不能指向其他目录。")
        path.mkdir(mode=0o700, exist_ok=True)
        if os.name == "posix":
            path.chmod(0o700)
    # The CLI owns its credentials. Only its child process receives this
    # profile. In particular, don't inherit API keys, endpoints or a host CLI session.
    allowed = (
        "HOME",
        "USER",
        "PATH",
        "LANG",
        "LC_ALL",
        "TMPDIR",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "SystemRoot",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "TERM",
    )
    env = {k: os.environ[k] for k in allowed if k in os.environ}
    env["CODEX_HOME"] = str(folder)
    return [
        binary,
        "-c",
        'cli_auth_credentials_store="file"',
        "-c",
        'forced_login_method="chatgpt"',
        *args,
    ], env


def _run(*args, cwd=None, timeout=12, interactive=False, prompt=None):
    try:
        cmd, env = _command(*args)
        with tempfile.TemporaryDirectory(prefix="xrdpilot-cli-") as isolated:
            return subprocess.run(
                cmd,
                cwd=cwd or isolated,
                env=env,
                timeout=timeout,
                input=prompt,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=None if interactive or prompt is not None else subprocess.DEVNULL,
                stdout=None if interactive else subprocess.DEVNULL,
                stderr=None if interactive else subprocess.DEVNULL,
            ).returncode
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Codex CLI 响应超时，请检查网络和登录状态。") from exc
    except OSError as exc:
        raise RuntimeError("无法运行 Codex CLI，请检查安装与个人目录权限。") from exc


def logged_in():
    executable()
    if not profile().exists():
        return False
    return _run("login", "status") == 0


def require_login():
    if not logged_in():
        raise RuntimeError("请先在工作台登录个人 Codex CLI，或运行 xrdpilot login。")


def login(*, device=False, interactive=True):
    args = ("login", "--device-auth") if device else ("login",)
    return _run(*args, timeout=300, interactive=interactive)


def logout():
    if _run("logout") or logged_in():
        raise RuntimeError("未能退出 XRDpilot 的 Codex 账号，请检查 CLI。")


def execute(args, prompt, cwd):
    require_login()
    return _run("exec", *args, "-", prompt=prompt, cwd=cwd, timeout=105)
