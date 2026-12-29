STEP_SENT_FILE = "out.sent"


def split_head_tail(data: bytes, budget: int) -> tuple[bytes, bytes] | None:
    """Head and tail of ``data`` within ``budget`` bytes (half each), cut after newlines; None when it fits.

    Cuts fall only right after a ``\\n`` byte (or at the end of the data), so no UTF-8 character is
    split; a line longer than its half of the budget is dropped rather than cut.
    """
    if budget <= 0:
        raise ValueError(f"truncation budget must be a positive byte count: {budget!r}")
    if len(data) <= budget:
        return None
    head_budget = budget // 2
    tail_budget = budget - head_budget
    head_end = data.rfind(b"\n", 0, head_budget) + 1
    tail_start = len(data) - tail_budget
    if data[tail_start - 1:tail_start] != b"\n":
        nl = data.find(b"\n", tail_start)
        tail_start = len(data) if nl < 0 else nl + 1
    return data[:head_end], data[tail_start:]


def truncation_marker(original_bytes: int, kept_bytes: int) -> bytes:
    """Line placed between head and tail telling the model the operator shortened the output on purpose."""
    omitted = original_bytes - kept_bytes
    return (
        f"[OUTPUT TRUNCATED ON PURPOSE BY THE OPERATOR: kept {kept_bytes} of {original_bytes} bytes "
        f"(head and tail), omitted {omitted} bytes here. This gap is intentional and is not a command failure.]\n"
    ).encode("utf-8")


def truncation_trailer(original_bytes: int, kept_bytes: int) -> bytes:
    """Closing line after the tail so the notice also follows the step's END line."""
    return (
        f"[OUTPUT ABOVE WAS TRUNCATED ON PURPOSE BY THE OPERATOR: kept {kept_bytes} of {original_bytes} bytes; "
        f"see the marker where the gap is.]\n"
    ).encode("utf-8")


def compose_truncated_output(head: bytes, tail: bytes, original_bytes: int) -> bytes:
    """Shortened payload: head, gap marker, tail, and a closing notice on its own line."""
    kept = len(head) + len(tail)
    sep = b"\n" if tail and not tail.endswith(b"\n") else b""
    return (
        head + truncation_marker(original_bytes, kept) + tail + sep
        + truncation_trailer(original_bytes, kept)
    )


def clear_step_truncation(step_dir: Path) -> None:
    """Drop <step>/out.sent and the truncation fields of <step>/meta.json."""
    (step_dir / STEP_SENT_FILE).unlink(missing_ok=True)
    patch_step_meta(step_dir, {"truncated": None, "truncation": None})


def truncate_step_output(out_path: Path, source: Path, budget: int) -> dict[str, object] | None:
    """Write <step>/out.sent (head, marker, tail of ``source``) and record it in meta.json.

    ``<step>/out`` and ``source`` stay untouched. Returns the recorded sizes, or None when
    ``source`` fits the budget (any earlier truncation is then cleared and the output goes whole).
    """
    step_dir = out_path.parent
    if not (step_dir / "meta.json").is_file():
        raise ValueError(f"cannot truncate {out_path}: missing {step_dir / 'meta.json'}")
    data = source.read_bytes()
    parts = split_head_tail(data, budget)
    if parts is None:
        clear_step_truncation(step_dir)
        return None
    head, tail = parts
    kept = len(head) + len(tail)
    info: dict[str, object] = {
        "original_bytes": len(data),
        "kept_bytes": kept,
        "omitted_bytes": len(data) - kept,
        "budget_bytes": int(budget),
        "source_sha256": hashlib.sha256(data).hexdigest(),
    }
    fd = os.open(step_dir / STEP_SENT_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(compose_truncated_output(head, tail, len(data)))
    patch_step_meta(step_dir, {"truncated": True, "truncation": info})
    return info


def valid_step_truncation(out_path: Path, source: Path) -> dict[str, object] | None:
    """Recorded truncation of a step when <step>/out.sent still matches ``source``; None otherwise.

    A later edit or re-run of the output changes the source digest, so a stale out.sent is ignored.
    """
    if out_path.name != "out" or not out_path.with_name(STEP_SENT_FILE).is_file():
        return None
    meta = read_step_meta(out_path.parent)
    info = meta.get("truncation")
    if meta.get("truncated") is not True or not isinstance(info, dict):
        return None
    try:
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
    except OSError:
        return None
    return dict(info) if info.get("source_sha256") == digest else None
