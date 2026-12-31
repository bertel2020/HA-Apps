"""Vorfahrt für die Aufnahme: Rechnende Wartung hält an, solange Werte gespeichert werden.

Python führt immer nur einen Thread aus. Die Aufnahme gibt das Rechenrecht bei jedem kleinen Datenbank- und
Dateizugriff ab und wartet danach, bis ein rechnender Thread es wieder hergibt (sys.getswitchinterval). Neben der
Duplikatsuche dauerte ein Paket von 100 Werten dadurch Sekunden statt Bruchteile davon, Home Assistant brach ab und
sendete es erneut (HA-Zeitarchiv, Issue 25).

Die Wartung ruft in ihren Schleifen über Rohzeilen breathe() auf. Es wirkt nur in Threads innerhalb von background()
und nie, solange der Thread eine Speichersperre hält: Auf die könnte die Aufnahme gerade warten."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from . import timing

#: So viele Zeilen rechnet die Wartung höchstens am Stück (wenige Millisekunden).
ROWS_PER_BREATH = 250
#: Längste Pause am Stück; danach rechnet die Wartung mindestens MIN_RUN_SECONDS, sonst käme sie bei einem
#: Dauerstrom von Werten nie ans Ende.
MAX_PAUSE_SECONDS = 2.0
MIN_RUN_SECONDS = 0.5

#: So lange darf ein rechnender Thread einen wartenden aufhalten (Python-Standard: 5 ms). Gegen Rechenarbeit, die nicht
#: pausiert (Seiten der Oberfläche, Arbeit unter einer Speichersperre): 100 Werte 2,2 statt 9,4 s in der Messung.
SWITCH_INTERVAL_SECONDS = 0.001

_condition = threading.Condition()
_writers = 0
_local = threading.local()


def shorten_switch_interval() -> None:
    """Beim Start der App aufzurufen; gilt für den ganzen Prozess."""
    sys.setswitchinterval(SWITCH_INTERVAL_SECONDS)


@contextmanager
def writing() -> Iterator[None]:
    """Umschließt das Speichern eines Pakets."""
    global _writers
    with _condition:
        _writers += 1
    try:
        yield
    finally:
        with _condition:
            _writers -= 1
            if _writers == 0:
                _condition.notify_all()


@contextmanager
def background() -> Iterator[None]:
    """Kennzeichnet die Arbeit dieses Threads als Wartung, die warten darf."""
    before = getattr(_local, "background", False)
    _local.background = True
    try:
        yield
    finally:
        _local.background = before


@contextmanager
def holding_lock() -> Iterator[None]:
    """Der Thread hält eine Speichersperre (StorageCoordinator) und darf nicht pausieren. Gezählt wird nur in der
    Wartung: Ein gestreamter Export gibt seine Sperre womöglich in einem anderen Thread frei."""
    if not getattr(_local, "background", False):
        yield
        return
    _local.locks = getattr(_local, "locks", 0) + 1
    try:
        yield
    finally:
        _local.locks -= 1


def breathe() -> None:
    """Wartet in der Wartung, bis kein Paket mehr gespeichert wird, höchstens MAX_PAUSE_SECONDS."""
    if not _writers or not getattr(_local, "background", False) or getattr(_local, "locks", 0):
        return
    if time.monotonic() < getattr(_local, "run_until", 0.0):
        return
    with timing.phase("pause"), _condition:
        idle = _condition.wait_for(lambda: _writers == 0, timeout=MAX_PAUSE_SECONDS)
    if not idle:
        _local.run_until = time.monotonic() + MIN_RUN_SECONDS
