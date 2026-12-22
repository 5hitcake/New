"""Startet die Prüfungen für das englische Kit in einem eigenen Prozess (Sprache wird beim Start festgelegt)."""
import os
import subprocess
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))


def test_englisches_kit():
    env = {**os.environ, "KIT_SPRACHE": "en", "KIT_INHALT": "en"}
    ergebnis = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               os.path.join("tests", "englisch_pruefungen.py")],
                              cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert ergebnis.returncode == 0, ergebnis.stdout[-4000:] + ergebnis.stderr[-2000:]


def test_weitere_inhaltssprachen():
    """Deutsches Kit (Meldungen deutsch), Posts auf Spanisch bzw. Polnisch."""
    for sprache in ("es", "pl"):
        env = {**os.environ, "KIT_SPRACHE": "de", "KIT_INHALT": sprache}
        ergebnis = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                                   os.path.join("tests", "sprachen_pruefungen.py")],
                                  cwd=ROOT, env=env, capture_output=True, text=True, check=False)
        assert ergebnis.returncode == 0, sprache + ergebnis.stdout[-4000:] + ergebnis.stderr[-2000:]
