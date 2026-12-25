"""One run = immutable input copy, one or more independent engine directories."""
import io
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from . import codex_cli, core, events, figures


def project():
    return Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def refine(
    root,
    raw,
    cifs,
    engines,
    wavelength,
    coeffs,
    config="pilot.local.toml",
    progress=print,
    *,
    options=None,
    agent_settings=None,
    candidates=(),
    on_event=None,
):
    if agent_settings is not None and options is not None:
        raise ValueError("Choose Agent or manual settings")
    provider = (agent_settings or {}).get("provider") or {}
    if provider.get("kind") == "codex":
        codex_cli.require_login()
    root = Path(root)
    data = root / "inputs"
    data.mkdir(parents=True, exist_ok=False)
    for p in [raw, *cifs, *candidates]:
        if (data / p.name).exists():
            raise ValueError("Duplicate filename: " + p.name)
        shutil.copyfile(p, data / p.name)
    done = []
    errors = {}
    for engine in engines:
        dest = root / engine
        progress(figures.LABEL[engine])
        events.emit(on_event, engine, "start")
        try:
            hosts = [data / c.name for c in cifs]
            if agent_settings is None:
                core.prepare(data / raw.name, hosts, dest, wavelength, coeffs, options)
                core.execute(engine, dest, config, on_event=on_event)
                result = core.verify(engine, dest)
                events.emit(
                    on_event, engine, "manual", folder=dest, retained=result["Rwp"]
                )
            else:
                settings = dict(agent_settings)
                if settings.get("provider"):
                    from .feedback import optimize

                    seed = settings.pop("seed", None)
                    if seed:
                        path = Path(seed)
                        settings["seed"] = (
                            path if (path / "result.json").exists() else path / engine
                        )
                else:
                    from .agent import optimize
                result = optimize(
                    root,
                    data / raw.name,
                    hosts,
                    [data / c.name for c in candidates],
                    engine,
                    wavelength,
                    coeffs,
                    config,
                    progress,
                    on_event=on_event,
                    **settings,
                )
            events.emit(on_event, engine, "export")
            figures.save_grid([dest], dest / "plot", dpi=600)
            done.append(result)
            events.emit(on_event, engine, "done", retained=result["Rwp"])
        except Exception as exc:
            errors[engine] = str(exc)
            (root / (engine + "-error.txt")).write_text(str(exc))
            events.emit(on_event, engine, "error", reason=str(exc))
    if done:
        events.emit(on_event, done[-1]["engine"], "summary")
        figures.summarize(root)
    return done, errors


def archive(root):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if (
                path.is_file()
                and not path.is_symlink()
                and not any(p.startswith(".") for p in rel.parts)
            ):
                z.write(path, rel)
    return stream.getvalue()
