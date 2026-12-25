import numpy as np
from scipy.signal import find_peaks


def residuals(folder):
    """Rank separated ±0.25° windows by contribution to weighted SSE."""
    x, y, c, b, d = np.loadtxt(folder / "profile.csv", delimiter=",", skiprows=1).T
    score = d**2 / np.maximum(y, 1)
    if score.sum() == 0:
        return []
    n = min((len(x) - 1) // 2, max(1, round(0.25 / np.median(np.diff(x)))))
    rolling = np.convolve(score, np.ones(2 * n + 1), mode="same")
    peaks, _ = find_peaks(np.r_[-1, rolling, -1], distance=2 * n + 1)
    rows = []
    for k in sorted(peaks - 1, key=lambda i: rolling[i], reverse=True)[:5]:
        lo, hi = max(0, k - n), min(len(x), k + n + 1)
        j = lo + score[lo:hi].argmax()
        rows.append(
            {
                "2θ 区间 (°)": f"{x[lo]:.2f} – {x[hi-1]:.2f}",
                "最大偏差位置 (°)": round(float(x[j]), 3),
                "观测 − 计算": round(float(d[j]), 2),
                "加权残差平方和占比 (%)": round(float(100 * rolling[k] / score.sum()), 2),
            }
        )
    return rows


def peaks(folder):
    """Detect signed extrema on a diagnostic copy only. Keep coordinates local."""
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import peak_widths

    x, y, c, b, d = np.loadtxt(folder / "profile.csv", delimiter=",", skiprows=1).T
    dx = float(np.median(np.diff(x)))
    z = d / np.sqrt(y.clip(1))
    smooth = gaussian_filter1d(z, max(0.5, 0.025 / dx))
    slow = gaussian_filter1d(z, max(1, 0.32 / dx))
    signal = (c - b).clip(0)
    maximum = max(float(signal.max()), 1e-12)
    host = find_peaks(signal, prominence=0.025 * maximum)[0]
    widths = peak_widths(signal, host)[0] * dx
    typical = float(np.median(widths)) if len(widths) else 0.2
    events = []
    for sign in (1, -1):
        loc, stats = find_peaks(
            sign * smooth, height=1.6, prominence=2.4, distance=max(1, 0.09 / dx)
        )
        sizes = peak_widths(sign * smooth, loc)[0] * dx
        for i, width, prom in zip(loc, sizes, stats["prominences"]):
            if width < max(0.035, 1.5 * dx):
                continue
            j = np.argmin(abs(host - i)) if host.size else None
            near = j is not None and abs(host[j] - i) * dx < max(0.13, 1.35 * widths[j])
            if near:
                center = host[j]
                h = max(2, round(0.6 * widths[j] / dx))
                left = smooth[max(0, center - h) : center].mean()
                right = smooth[center + 1 : center + 1 + h].mean()
                if left * right < 0 and min(abs(left), abs(right)) > 0.8:
                    kind = "shift"
                elif (
                    max(left, right) < -0.5
                    and smooth[center] > 1
                    or min(left, right) > 0.5
                    and smooth[center] < -1
                ):
                    kind = "width"
                else:
                    kind = "host"
            elif width > min(0.85, max(0.45, 2.5 * typical)):
                kind = "broad"
            elif sign > 0 and signal[i] < 0.05 * maximum:
                kind = "isolated"
            else:
                kind = "other"
            events.append(
                dict(
                    angle=round(float(x[i]), 4),
                    width=round(float(width), 4),
                    kind=kind,
                    sign=sign,
                    prominence=round(float(prom), 2),
                    band=min(2, 3 * int(i) // len(x)),
                )
            )
    events.sort(key=lambda e: -e["prominence"])
    # Relative energy and counts in three angular bands, without peak positions.
    bins = [
        dict(
            slow=round(100 * float(slow[g] @ slow[g]) / max(float(z[g] @ z[g]), 1e-12)),
            **{
                k: sum(e["band"] == n and e["kind"] == k for e in events)
                for k in ("isolated", "broad", "shift", "width", "host")
            },
        )
        for n, g in enumerate(np.array_split(np.arange(len(x)), 3))
    ]
    return dict(events=events, width=round(typical, 4), bins=bins)
