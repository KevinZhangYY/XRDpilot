"""Input readers adapted from XRD-peaking. Single CW scans only."""
import re
import struct
from pathlib import Path
import numpy as np

CU_KA1 = 1.5406


def parse_bruker_fi(path_or_bytes):
    """Read FI/DA float32 data using the declared block length and point count.

    The FI producer is not inferred from its magic. Match scan angles against
    the complete DA block, never against an arbitrary suffix of its intensities.
    """
    raw = (
        path_or_bytes
        if isinstance(path_or_bytes, (bytes, bytearray))
        else open(path_or_bytes, "rb").read()
    )
    n = len(raw)

    blocks = []
    for match in re.finditer(rb"DA\x00\x00", raw):
        block = match.start()
        if block + 20 > n:
            continue
        payload_bytes = struct.unpack_from("<I", raw, block + 8)[0]
        width, kind, count = struct.unpack_from("<HHI", raw, block + 12)
        offset = block + 20
        if (
            width != 4
            or kind != 1
            or count < 2
            or payload_bytes != 8 + 4 * count
            or offset + 4 * count != n
        ):
            continue
        inten = np.frombuffer(raw, dtype="<f4", count=count, offset=offset)
        if np.isfinite(inten).all() and np.all(inten >= 0):
            blocks.append((block, offset, count, inten))
    if len(blocks) != 1:
        raise ValueError("FI 未找到唯一、完整且长度匹配的 DA 强度数据块")
    block, offset, count, inten = blocks[0]
    triples = set()
    for pos in range(0, block - 11, 2):
        start, end, step = struct.unpack_from("<fff", raw, pos)
        if (
            0 <= start < end <= 180
            and 0.0001 <= step <= 1
            and abs(start + (count - 1) * step - end) < max(1e-4, step * 0.01)
        ):
            triples.add((float(start), float(end), float(step)))
    if len(triples) != 1:
        raise ValueError("FI 扫描角度与 DA 声明点数不一致或存在歧义")
    start, end, step = triples.pop()
    tt = start + np.arange(count) * step
    return {
        "tt": tt,
        "I": inten.astype(float),
        "lam": 1.5406,
        "anode": "Cu",
        "meta": (
            f"FI/DA, {count} pts, {tt[0]:.2f}–{tt[-1]:.2f}°, " f"step {step:.5f}°"
        ),
        "data_offset_bytes": offset,
        "declared_point_count": count,
    }


def parse_rigaku_ras(path_or_bytes):
    """Rigaku ascii RAS: '*RAS_INT_START' ... pairs of (2theta, intensity)."""
    text = (
        decode_bytes(path_or_bytes)
        if isinstance(path_or_bytes, (bytes, bytearray))
        else path_or_bytes
    )
    rows = []
    inside = False
    for ln in text.splitlines():
        s = ln.strip()
        u = s.upper()
        if u.startswith("*RAS_INT_START"):
            inside = True
            continue
        if u.startswith("*RAS_INT_END"):
            break
        if inside:
            toks = re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s)
            if len(toks) >= 2:
                rows.append((float(toks[0]), float(toks[1])))
    if len(rows) < 20:
        raise ValueError("Rigaku 文件中未找到 *RAS_INT_START 数据段")
    arr = np.array(rows)
    lam_m = re.search(r"X?RAY\s*WAVELENGTH\s*([\d.]+)", text, re.I)
    lam = float(lam_m.group(1)) if lam_m else CU_KA1
    return {
        "tt": arr[:, 0],
        "I": arr[:, 1],
        "lam": lam,
        "meta": f"Rigaku RAS, {len(arr)} pts, " f"{arr[0, 0]:.2f}–{arr[-1, 0]:.2f}°",
    }


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read(path):
    path = Path(path)
    raw = path.read_bytes()
    if raw.startswith(b"FI\0\0"):
        p = parse_bruker_fi(raw)
        x, y = p["tt"], p["I"]
    elif raw.startswith(b"RAW1.01") and len(raw) > 1016:
        size, n = struct.unpack_from("<II", raw, 712)
        (start,) = struct.unpack_from("<d", raw, 728)
        (step,) = struct.unpack_from("<d", raw, 888)
        (extra,) = struct.unpack_from("<I", raw, 968)
        if size != 304 or len(raw) != 712 + size + extra + n * 4:
            raise ValueError("Unsupported RAW1.01 range count or header length")
        x = start + np.arange(n) * step
        y = np.frombuffer(raw, dtype="<f4", offset=712 + size + extra).astype(float)
    elif path.suffix.lower() == ".ras":
        p = parse_rigaku_ras(raw)
        x, y = p["tt"], p["I"]
    elif path.suffix.lower() in (".xml", ".xrdml"):
        from xml.etree import ElementTree as ET

        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise ValueError("Unsupported XML header")
        root = ET.fromstring(raw)
        for e in root.iter():
            e.tag = e.tag.split("}")[-1].lower()
        (pos,) = [
            e for e in root.iter("positions") if e.get("axis", "").lower() == "2theta"
        ]
        (inten,) = [e for e in root.iter() if e.tag in ("counts", "intensities")]
        y = np.array(" ".join(inten.itertext()).split(), float)
        if pos.find("startposition") is not None:
            x = np.linspace(
                float(pos.findtext("startposition")),
                float(pos.findtext("endposition")),
                len(y),
            )
        else:
            x = np.array(" ".join(pos.itertext()).split(), float)
    else:
        rows = []
        for line in decode_bytes(raw).splitlines():
            line = line.strip()
            if not line or line[0] in "#!;/":
                continue
            parts = line.replace(",", " ").split()
            try:
                rows.append((float(parts[0]), float(parts[1])))
            except (ValueError, IndexError):
                if rows:
                    raise ValueError("Malformed data row: " + line[:60])
        x, y = np.asarray(rows).T
    if (
        len(x) != len(y)
        or len(x) < 20
        or not np.isfinite([x, y]).all()
        or x[0] < 0
        or x[-1] >= 180
        or np.min(y) < 0
        or y.max() <= 0
        or np.any(np.diff(x) <= 0)
        or not np.allclose(np.diff(x), np.diff(x)[0], atol=1e-6)
    ):
        raise ValueError("Expected one uniform 2θ scan with nonnegative counts")
    return x, y
