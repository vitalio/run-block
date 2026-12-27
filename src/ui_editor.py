# Explicit 1;1H keeps the bare ESC[H frame-start marker unique to pager frames.
def _editor_handoff_enter() -> str:
    return screen_input_off() + _ANSI_RESET + "\033[2J\033[1;1H\033[?25h"


def _editor_handoff_exit() -> str:
    return "\033[?1049h" + _ANSI_RESET + "\033[2J\033[?25l" + screen_input_on()


_LINE_ARG_EDITORS = frozenset({"vi", "vim", "nvim", "view", "nano", "emacs"})


class _ExternalEditorScreen:
    """Hand the alternate screen to an external editor and reclaim it afterwards."""

    __slots__ = ("_tty_w",)

    def __init__(self, tty_w) -> None:
        self._tty_w = tty_w

    def __enter__(self) -> None:
        self._tty_w.write(_editor_handoff_enter())
        self._tty_w.flush()

    def __exit__(self, *exc_info) -> None:
        self._tty_w.write(_editor_handoff_exit())
        self._tty_w.flush()


def _editor_command_with_line(cmd: list[str], line: int | None) -> list[str]:
    if line and cmd and Path(cmd[0]).name in _LINE_ARG_EDITORS:
        return [*cmd, f"+{line}"]
    return list(cmd)
