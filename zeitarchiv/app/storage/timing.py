"""Wofür die Zeit eines langsamen Vorgangs draufging (Pakete der Aufnahme, Ausreißer-Messung).

„Das Paket brauchte 217 s“ sagt nicht, ob es auf eine Sperre, auf die Festplatte oder auf Rechenzeit gewartet hat.
Innerhalb von track() teilt sich die Zeit des Threads auf benannte Abschnitte auf: Es läuft immer genau einer, ein
innerer Abschnitt hält den äußeren an, zusammen ergeben sie die Gesamtdauer. Außerhalb von track() kostet ein Abschnitt
nur eine Abfrage."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

try:
    import resource
except ImportError:  # Windows
    resource = None

#: Abschnitt für alles, was keinen eigenen Namen hat.
OTHER = "other"
_PROC_STATUS = Path("/proc/self/status")
_local = threading.local()


class Timing:
    def __init__(self) -> None:
        self.seconds: dict[str, float] = {OTHER: 0.0}
        self.counts: dict[str, int] = {}
        self._stack = [OTHER]
        self._mark = self._started = time.perf_counter()
        self._cpu = time.thread_time()
        self._faults = _page_faults()
        self.total = self.cpu = 0.0
        self.page_faults: int | None = None

    def _charge(self) -> None:
        now = time.perf_counter()
        name = self._stack[-1]
        self.seconds[name] = self.seconds.get(name, 0.0) + now - self._mark
        self._mark = now

    def enter(self, name: str) -> None:
        self._charge()
        self._stack.append(name)

    def leave(self) -> None:
        self._charge()
        self._stack.pop()

    def finish(self) -> None:
        self._charge()
        self.total = self._mark - self._started
        self.cpu = time.thread_time() - self._cpu
        faults = _page_faults()
        self.page_faults = None if faults is None or self._faults is None else faults - self._faults

    def fields(self, names: tuple[str, ...]) -> str:
        """``name_ms=…`` je Abschnitt (auch 0, damit die Zeilen vergleichbar bleiben), dann Rechenzeit und Nachladen."""
        parts = [f"{name}_ms={self.seconds.get(name, 0.0) * 1000:.1f}" for name in (*names, OTHER)]
        parts.append(f"cpu_ms={self.cpu * 1000:.1f}")
        parts.append(f"page_faults={'-' if self.page_faults is None else self.page_faults}")
        return " ".join(parts)


def _page_faults() -> int | None:
    """Wie oft der Prozess Speicher von der Platte nachladen musste (Auslagerung, verdrängter Programmcode)."""
    return None if resource is None else resource.getrusage(resource.RUSAGE_SELF).ru_majflt


@contextmanager
def track() -> Iterator[Timing]:
    before = getattr(_local, "timing", None)
    timing = _local.timing = Timing()
    try:
        yield timing
    finally:
        _local.timing = before
        timing.finish()


def enter(name: str) -> None:
    timing = getattr(_local, "timing", None)
    if timing is not None:
        timing.enter(name)


def leave() -> None:
    timing = getattr(_local, "timing", None)
    if timing is not None:
        timing.leave()


@contextmanager
def phase(name: str) -> Iterator[None]:
    enter(name)
    try:
        yield
    finally:
        leave()


def timed_iter[T](name: str, items: Iterable[T]) -> Iterator[T]:
    """Misst nur das Holen des jeweils nächsten Elements, nicht dessen Verarbeitung."""
    iterator = iter(items)
    while True:
        with phase(name):
            try:
                item = next(iterator)
            except StopIteration:
                return
        yield item


def count(name: str, amount: int = 1) -> None:
    timing = getattr(_local, "timing", None)
    if timing is not None:
        timing.counts[name] = timing.counts.get(name, 0) + amount


def memory_fields() -> str:
    """Arbeitsspeicher und Auslagerung des Prozesses in MB; „-“, wo das System sie nicht nennt (nur Linux tut es)."""
    values = {"VmRSS": "-", "VmSwap": "-"}
    try:
        for line in _PROC_STATUS.read_text(encoding="ascii", errors="replace").splitlines():
            name, _, rest = line.partition(":")
            if name in values:
                values[name] = str(int(rest.split()[0]) // 1024)
    except (OSError, ValueError, IndexError):
        pass
    return f"memory_mb={values['VmRSS']} swap_mb={values['VmSwap']}"
