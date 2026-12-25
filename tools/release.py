"""Build from an allowlist in a clean directory, never from a user's projects."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
NAME = f"XRDpilot-{VERSION}"
SHARED = """LICENSE CITATION.cff README.md README.en.md QUICKSTART.md XRDpilot.command
    docs/guide.md docs/assets/xrdpilot.png docs/assets/mark.svg docs/assets/peaks.png docs/assets/peaks-dark.png
    pilot.example.toml .streamlit/config.toml examples/demo.xy examples/demo.cif""".split()
MODULES = """__init__ agent benchmark cli codex_cli controls core diagnostics
    events feedback figures live pattern providers screen structure ui workbench workflow
    engines/__init__ engines/fullprof engines/gsas_worker""".split()
SOURCE = SHARED + [
    "pyproject.toml",
    ".gitignore",
    "examples/demo.py",
    "tools/install.py",
    "tools/readme_figures.py",
    "tools/release.py",
    "src/xrdpilot/pilot.example.toml",
    "src/xrdpilot/workbench.css",
    *[f"src/xrdpilot/{module}.py" for module in MODULES],
    *[
        f"tests/test_{name}.py"
        for name in ("agent", "codex_cli", "feedback", "pilot", "residuals")
    ],
]


def pack(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, file in sorted(entries.items()):
            bundle.write(file, f"{path.stem}/{name}")


def build(tmp):
    stage = tmp / "src-release"
    for name in SOURCE:
        original = ROOT / name
        if original.resolve() != original or not original.is_file():
            raise ValueError(f"Missing or linked release input: {name}")
        target = stage / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(original, target)
        if name == "XRDpilot.command":
            target.chmod(0o755)
    if (stage / "pilot.example.toml").read_bytes() != (
        stage / "src/xrdpilot/pilot.example.toml"
    ).read_bytes():
        raise ValueError("CLI configuration template differs from release template")
    source = tmp / f"{NAME}-source.zip"
    pack(source, {name: stage / name for name in SOURCE})
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--disable-pip-version-check",
            "--no-index",
            "--no-build-isolation",
            "--no-deps",
            "--wheel-dir",
            str(tmp),
            ".",
        ],
        cwd=stage,
        check=True,
    )
    wheel = tmp / f"xrdpilot-{VERSION}-py3-none-any.whl"
    with zipfile.ZipFile(wheel) as archive:
        expected = {
            name.removeprefix("src/") for name in SOURCE if name.startswith("src/")
        }
        files = {name for name in archive.namelist() if ".dist-info/" not in name}
        if files != expected:
            raise ValueError(f"Unexpected wheel contents: {expected ^ files}")
    bundle = tmp / f"{NAME}.zip"
    pack(
        bundle,
        {
            **{name: stage / name for name in SHARED},
            "install.py": stage / "tools/install.py",
            wheel.name: wheel,
        },
    )
    manifest = tmp / f"{NAME}-SHA256SUMS.txt"
    artifacts = [bundle, source, wheel]
    manifest.write_text(
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
            for p in artifacts
        ),
        encoding="ascii",
    )
    DIST.mkdir(exist_ok=True)
    for path in artifacts + [manifest]:
        shutil.copyfile(path, DIST / path.name)
        print(path.name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        build(Path(work))
