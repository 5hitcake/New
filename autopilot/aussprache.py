"""Aussprache-Liste: so spricht der Sprecher schwierige Namen und Wörter richtig aus.

Datei inhalte/aussprache.txt (englisches Kit: content/pronunciation.txt), eine Zeile pro Wort:
    Tyr = Tür
    Worcestershire = Wustersher
Links steht das Wort wie im Untertitel, rechts, wie es gesprochen werden soll. Geändert wird nur der
gesprochene Text, im Bild und in der Caption bleibt die richtige Schreibweise.
"""
import os
import re

from .einstellungen import INHALTE
from .sprache import t

DATEI = os.path.join(INHALTE, t("aussprache.txt", "pronunciation.txt"))
if not os.path.exists(DATEI):
    DATEI = os.path.join(INHALTE, "aussprache.txt")


def laden(pfad=None):
    """{Wort: Aussprache} aus der Datei. Zeilen mit # sind Erklärungen."""
    pfad = pfad or DATEI
    liste = {}
    if not os.path.exists(pfad):
        return liste
    with open(pfad, encoding="utf-8-sig") as f:
        for zeile in f:
            zeile = zeile.strip()
            if not zeile or zeile.startswith("#") or "=" not in zeile:
                continue
            wort, _, sprich = zeile.partition("=")
            wort, sprich = wort.strip(), sprich.strip()
            if wort and sprich:
                liste[wort] = sprich
    return liste


def anwenden(text, liste=None):
    """Ersetzt die Wörter aus der Liste im gesprochenen Text (ganze Wörter, Groß-/Kleinschreibung egal)."""
    liste = laden() if liste is None else liste
    for wort in sorted(liste, key=len, reverse=True):  # längere zuerst: "New York" vor "York"
        text = re.sub(r"(?<![\w])" + re.escape(wort) + r"(?![\w])", liste[wort], text, flags=re.IGNORECASE)
    return text
