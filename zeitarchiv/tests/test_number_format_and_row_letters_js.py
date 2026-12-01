"""Frontend-Befunde F-M2 und F-M3 des Code-Reviews 2026-11-30, in Node gegen die echten Dateien."""

from __future__ import annotations

import json
import subprocess

from _paths import APP_JS

_RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const dir = process.argv[1];
const ctx = {window: {ZA_FORMAT: 'en-US'}, console, t: (s) => s, document: {documentElement: {lang: 'de'}}};
vm.createContext(ctx);
for (const name of ['number-format.js', 'table-compute.js']) {
  vm.runInContext(fs.readFileSync(dir + '/' + name, 'utf8'), ctx, {filename: name});
}
const out = vm.runInContext(process.argv[2], ctx);
console.log(JSON.stringify(out));
"""


def _eval(expression: str):
    result = subprocess.run(
        ["node", "-e", _RUNNER, str(APP_JS), expression], check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def test_large_numbers_are_not_rounded_in_front_of_the_decimal_point() -> None:
    """F-M3: toPrecision(4) machte aus 123 456 die Zahl 123 500."""
    assert _eval("window.NumberFormat.fmt(123456)") == "123,456"
    assert _eval("window.NumberFormat.fmt(-98765.4)") == "-98,765"
    assert _eval("window.NumberFormat.fmt(1234.5)") == "1,235"


def test_small_numbers_keep_four_significant_digits() -> None:
    assert _eval("window.NumberFormat.fmt(123.456)") == "123.5"
    assert _eval("window.NumberFormat.fmt(0.1234567)") == "0.124"
    assert _eval("window.NumberFormat.fmt(0)") == "0"
    assert _eval("window.NumberFormat.fmt(12.3456, 1)") == "12.3"  # explizite Stellen bleiben


def test_row_letters_do_not_start_over_after_z() -> None:
    """F-M2: Ab der 27. Datenzeile begann es wieder bei A, und Formeln rechneten still mit der falschen Zeile."""
    letters = _eval(
        "window.TableCompute.rowLetters(Array.from({length: 28}, (_, i) => ({row_type: i === 3 ? 'separator' : 'entity'})))"
    )
    assert letters[0] == "A" and letters[2] == "C" and letters[3] is None and letters[4] == "D"
    data_letters = [letter for letter in letters if letter]
    assert data_letters[:26] == [chr(65 + i) for i in range(26)]
    assert data_letters[26:] == []  # 27 Datenzeilen: keine mehr mit Buchstabe
    assert len(set(data_letters)) == len(data_letters)


def test_formulas_accept_comma_and_point_in_every_number_format() -> None:
    """F-N3: Eine gespeicherte Formel „A * 3,5“ zeigte „Fehler“, sobald die Oberfläche auf ein Format mit Punkt wechselte."""
    for locale in ("en-US", "de-DE"):
        runner = _RUNNER.replace("'en-US'", f"'{locale}'")
        result = subprocess.run(
            ["node", "-e", runner, str(APP_JS),
             "[window.TableCompute.evalFormula('A * 3,5', {A: 2}), window.TableCompute.evalFormula('A * 3.5', {A: 2}),"
             " window.TableCompute.evalFormula('(A + 0,5) * 2', {A: 1})]"],
            check=True, capture_output=True, text=True,
        )
        assert json.loads(result.stdout) == [7.0, 7.0, 3.0], locale


def test_a_malformed_number_in_a_formula_is_still_an_error() -> None:
    result = subprocess.run(
        ["node", "-e", _RUNNER, str(APP_JS),
         "(() => { try { window.TableCompute.evalFormula('A * 1,2,3', {A: 2}); return 'kein Fehler'; } catch (e) { return 'Fehler'; } })()"],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(result.stdout) == "Fehler"
