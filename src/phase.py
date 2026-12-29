# Phase channel: NDJSON card and run phase transitions on RUN_BLOCK_PHASE_FD.
#
# A caller that waits for `run` on a terminal passes an inherited descriptor
# number and reads one JSON object per transition: `waiting` (with `card`),
# `running`, and a final `done`. The channel is best effort: an unset,
# invalid, or closed descriptor and any write error leave the step untouched,
# and the first write error disables the channel for the rest of the process.

PHASE_FD_ENV = "RUN_BLOCK_PHASE_FD"
PHASE_SCHEMA = 1
PHASE_CARDS = ("start", "end", "reopen", "session")

_PHASE_STATE: dict[str, object] = {"fd": None, "ref": None, "last": None}


def phase_init() -> None:
    """Take RUN_BLOCK_PHASE_FD out of the environment and open the channel on a usable descriptor >= 3.

    Removing the variable keeps it away from every child (step, hooks, editor,
    clipboard); the descriptor itself is marked non-inheritable.
    """
    raw = os.environ.pop(PHASE_FD_ENV, None)
    _PHASE_STATE.update(fd=None, ref=None, last=None)
    if raw is None:
        return
    try:
        fd = int(raw.strip())
    except ValueError:
        return
    if fd < 3:
        return
    try:
        os.fstat(fd)
        os.set_inheritable(fd, False)
    except OSError:
        return
    _PHASE_STATE["fd"] = fd


def phase_bind(ref: str) -> None:
    """Name the step ref or session the following phase events describe."""
    if _PHASE_STATE["fd"] is not None:
        _PHASE_STATE["ref"] = ref


def _phase_emit(phase: str, card: str | None = None) -> None:
    fd, ref = _PHASE_STATE["fd"], _PHASE_STATE["ref"]
    if fd is None or ref is None:
        return
    key = (phase, card, ref)
    if _PHASE_STATE["last"] == key:
        return
    _PHASE_STATE["last"] = key
    event: dict[str, object] = {"schema": PHASE_SCHEMA, "event": "phase", "phase": phase}
    if card is not None:
        event["card"] = card
    event["ref"] = ref
    data = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        while data:
            data = data[os.write(int(fd), data):]
    except OSError:
        _PHASE_STATE["fd"] = None


def phase_waiting(card: str) -> None:
    """Report that a card waits for operator input; repeated reads on the same card emit nothing."""
    if card not in PHASE_CARDS:
        raise ValueError(f"unknown phase card: {card}")
    _phase_emit("waiting", card)


def phase_running() -> None:
    """Report that the step process is about to start."""
    _phase_emit("running")


def phase_done() -> None:
    """Emit the final `done` event (only after a ref was bound) and close the channel."""
    _phase_emit("done")
    _PHASE_STATE.update(fd=None, ref=None, last=None)
