"""Regressionstest für reproduzierbare Add-on-Laufzeitabhängigkeiten."""


import re

from _paths import ADDON





def test_runtime_requirements_are_fully_pinned_and_used_by_docker() -> None:
    locked = [
        line.strip()
        for line in (ADDON / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert locked
    assert all("==" in requirement for requirement in locked)
    assert not any(
        marker in requirement
        for requirement in locked
        for marker in (">=", "<=", "~=", ">", "<")
    )

    source = (ADDON / "requirements.in").read_text(encoding="utf-8")
    for direct in ("fastapi", "uvicorn", "pyarrow", "jinja2", "python-multipart"):
        assert direct in source

    dockerfile = (ADDON / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY requirements.txt ." in dockerfile
    assert "pip install --no-cache-dir -r requirements.txt" in dockerfile


def _pins(name: str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in (ADDON / name).read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.\-]+)==(\S+)", line)
        if match:
            pins[match.group(1).lower().replace("_", "-")] = match.group(2)
    return pins


def test_the_tests_run_against_exactly_the_versions_the_image_ships() -> None:
    """Code-Review F-N9: Die Pakete, die das Image enthält, müssen in der Testumgebung dieselben Versionen haben.

    ``requirements-dev.txt`` entstand getrennt von ``requirements.txt`` und trug später pydantic 2.13.5 gegen 2.13.4
    im Image: Die Tests prüften eine Version, die nie ausgeliefert wurde. Erneut auflösen mit
    ``uv pip compile requirements-dev.in ... -c requirements.txt``, dann bleibt es gleich."""
    shipped, tested = _pins("requirements.txt"), _pins("requirements-dev.txt")
    differing = {name: (version, tested.get(name)) for name, version in shipped.items() if tested.get(name) != version}
    assert differing == {}


def test_the_dev_lock_documents_the_constraint_on_the_shipped_pins() -> None:
    header = (ADDON / "requirements-dev.txt").read_text(encoding="utf-8").splitlines()[1]
    assert "-c requirements.txt" in header

