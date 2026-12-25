"""Install the adjacent release wheel into a private virtual environment."""
from pathlib import Path
import os
import subprocess
import sys
import venv


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("XRDpilot 需要 Python 3.11 或更高版本。")
    root = Path(__file__).resolve().parent
    wheels = list(root.glob("xrdpilot-*-py3-none-any.whl"))
    if len(wheels) != 1:
        raise SystemExit("请在解压后的用户部署包中运行 install.py。")
    env = root / ".venv"
    scripts = env / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = scripts / ("python" + suffix)
    if not python.is_file():
        venv.create(env, with_pip=True)
    subprocess.run([python, "-m", "pip", "install", wheels[0]], cwd=root, check=True)
    pilot = scripts / ("xrdpilot" + suffix)
    subprocess.run([pilot, "init"], cwd=root, check=True)
    print(f'启动工作台请在解压目录运行 "{pilot}" ui')


if __name__ == "__main__":
    main()
