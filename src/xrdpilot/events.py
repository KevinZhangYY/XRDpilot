"""In-process progress only. No display fields enter a planner request."""
from dataclasses import dataclass
import logging
from pathlib import Path


@dataclass(frozen=True)
class Update:
    engine: str
    stage: str
    number: int = 0
    action: str = ""
    diagnosis: str = ""
    reason: str = ""
    candidate: str = ""
    outcome: str = ""
    issues: tuple[str, ...] = ()
    trial: float | None = None
    retained: float | None = None
    folder: Path | None = None
    preview: object = None


def emit(listener, engine, stage, **fields):
    if listener is None:
        return
    update = Update(engine, stage, **fields)
    try:
        listener(update)
    except Exception:
        # Rendering must never turn a valid trial into a rejection.
        logging.getLogger(__name__).exception("Progress display failed at %s", stage)


def result(listener, engine, number, row, best, **plan):
    if row.get("failed"):
        outcome = "失败"
    elif row.get("diagnostic"):
        outcome = "对照"
    elif number == 0:
        outcome = "基准"
    elif best[0].name == row["action"]:
        outcome = "采纳"
    else:
        outcome = "回退"
    emit(
        listener,
        engine,
        "result",
        number=number,
        **plan,
        candidate=row.get("candidate", ""),
        outcome=outcome,
        issues=tuple(row.get("reasons", ())),
        trial=None if row.get("failed") else row.get("Rwp"),
        folder=best[0],
        retained=best[1]["Rwp"],
    )
