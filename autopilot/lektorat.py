"""Lektorat: macht aus einem korrekten Skript ein gutes.

Nach dem Schreiben (und dem Faktencheck) eines Sprecher-Reels:
1. Rechtschreibprüfung ohne KI mit dem freien Hunspell-Wörterbuch der Inhaltssprache (wird beim ersten
   Gebrauch aus github.com/wooorm/dictionaries geladen, nicht mit dem Kit verteilt). Findet erfundene Wörter
   wie "viciouso" oder Tippfehler. Groß geschriebene Wörter gelten als Namen und werden nicht geprüft.
2. Die KI überarbeitet das Skript als Lektor und Muttersprachler: flüssige Übergänge zwischen den Szenen,
   ein Hook, der neugierig macht, eine Schlussfrage, die sich auf die Geschichte bezieht, natürliche Sprache.
   Fakten, Namen, Zahlen und die Bildbeschreibungen bleiben unverändert.
3. Sicherheitsnetz: Hält das überarbeitete Skript die Regeln nicht ein, bleibt das alte. Bei Reels mit Quelle
   prüft der Faktencheck die neue Fassung; Szenen, in denen sich ein Fehler eingeschlichen hat, bekommen
   ihren alten (geprüften) Text zurück.
Klappt etwas nicht (kein Internet, KI-Fehler), wird das ungeänderte Skript verwendet.
"""
import copy
import json
import os
import re

from .einstellungen import ROOT
from .sprache import INHALT, INHALT_NAME, p, t

ORDNER = os.path.join(ROOT, ".woerterbuch")  # Download-Ordner (nicht im Repository)
QUELLE = "https://raw.githubusercontent.com/wooorm/dictionaries/main/dictionaries/{sprache}/index.{endung}"
WOERTERBUCH_NAME = {"pt": "pt"}  # pt = brasilianisches Portugiesisch (wie die Standard-Stimmen)
_dict = {}


def woerterbuch(sprache=INHALT, http=None):
    """Hunspell-Wörterbuch der Sprache oder None (dann gibt es keine Rechtschreibprüfung)."""
    if sprache in _dict:
        return _dict[sprache]
    _dict[sprache] = None
    try:
        from spylls.hunspell import Dictionary
    except ImportError:
        return None
    name = WOERTERBUCH_NAME.get(sprache, sprache)
    basis = os.path.join(ORDNER, name, "index")
    try:
        if not (os.path.exists(basis + ".aff") and os.path.exists(basis + ".dic")):
            import requests

            http = http or requests
            os.makedirs(os.path.dirname(basis), exist_ok=True)
            for endung in ("aff", "dic"):
                resp = http.get(QUELLE.format(sprache=name, endung=endung), timeout=120)
                resp.raise_for_status()
                with open(f"{basis}.{endung}", "wb") as f:
                    f.write(resp.content)
        _dict[sprache] = Dictionary.from_files(basis)
    except Exception as exc:  # noqa: BLE001 - ohne Wörterbuch eben ohne Rechtschreibprüfung
        print(t(f"  Lektorat: Wörterbuch nicht geladen ({type(exc).__name__})",
                f"  Proofreading: dictionary not loaded ({type(exc).__name__})"))
    return _dict[sprache]


def falsche_woerter(texte, namen=(), d=None):
    """Unbekannte, klein geschriebene Wörter aus den Texten. Groß geschriebene gelten als Namen
    (im Deutschen auch alle Substantive), sehr kurze Wörter werden nicht geprüft."""
    d = d or woerterbuch()
    if not d:
        return []
    namen = {n.lower() for n in namen}
    falsch = []
    for text in texte:
        for wort in re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", str(text).replace("*", "")):
            if wort[0].isupper() or len(wort) < 4 or wort.lower() in namen:
                continue
            teile = re.split(r"['’-]", wort)
            if all(d.lookup(x) or d.lookup(x.lower()) for x in teile if len(x) >= 3):
                continue
            if not d.lookup(wort):
                falsch.append(wort)
    return list(dict.fromkeys(falsch))


def grossgeschrieben(texte, d=None):
    """Nur Deutsch: groß geschriebenes Adjektiv mitten im Satz vor einem Substantiv ("eine *Soziale Hierarchie*").
    Ausnahmen wie "Schwarzes Meer" gibt es; deshalb nur ein Hinweis fürs Lektorat, keine Änderung."""
    if INHALT != "de":
        return []
    d = d or woerterbuch()
    if not d:
        return []
    funde = []
    for text in texte:
        for satz in re.split(r"(?<=[.!?])\s+", str(text).replace("*", "")):
            woerter = re.findall(r"[^\W\d_]+", satz)
            for a, b in zip(woerter[1:], woerter[2:]):
                if a[0].isupper() and b[0].isupper() and len(a) > 3 and d.lookup(a.lower()) \
                        and not d.lookup(b.lower()):
                    funde.append(f"{a} {b}")
    return list(dict.fromkeys(funde))


def _teile(skript):
    return [skript["hook"]["text"]] + [s["text"] for s in skript["szenen"]] + [skript.get("frage", "")]


def _woerter(text):
    return {w for w in re.findall(r"[^\W\d_]{4,}", str(text).replace("*", "").lower())}


def hinweise(skript):
    """Probleme, die das Lektorat beheben soll (ohne KI gefunden)."""
    h = []
    falsch = falsche_woerter(_teile(skript))
    if falsch:
        h.append(p("Diese Wörter sind vermutlich falsch geschrieben oder erfunden: ",
                   "These words are probably misspelled, invented or not " + INHALT_NAME + ": ")
                 + ", ".join(falsch[:12]) + p(". Ersetze sie durch richtige, gebräuchliche Wörter.",
                                               ". Replace them with correct, common words."))
    gross = grossgeschrieben(_teile(skript))
    if gross:
        h.append("Großschreibung prüfen: " + ", ".join(gross[:6]) + ". Adjektive vor einem Substantiv schreibt man "
                 "klein (\"eine soziale Hierarchie\"), außer in festen Namen wie \"Schwarzes Meer\".")
    inhalt = set().union(*(_woerter(s["text"]) for s in skript["szenen"])) | _woerter(skript["hook"]["text"])
    if skript.get("frage") and not _woerter(skript["frage"]) & inhalt:
        h.append(p("Die Schlussfrage bezieht sich auf nichts aus der Geschichte. Stelle eine Frage zu einer Figur, "
                   "einem Ort oder einem Ereignis aus den Szenen.",
                   "The closing question does not refer to anything in the story. Ask about a character, place or "
                   "event from the scenes."))
    return h


LEKTORAT = """Du bist Lektor und Muttersprachler und schreibst die besten Skripte für Instagram-Reels.
Du bekommst ein fertiges Reel-Skript (JSON). Überarbeite es und antworte NUR mit dem vollständigen JSON,
gleiche Schlüssel, gleiche Anzahl Szenen.
{auftrag}
1. Sprache: fehlerfreies, natürliches Deutsch, wie man es erzählen würde. Korrigiere jeden Grammatik- und
   Rechtschreibfehler, jedes erfundene Wort und jede holprige Übersetzung. Einfache Wörter, kurze Sätze zum Vorlesen.
2. Roter Faden: Jede Szene baut auf der vorigen auf, niemand muss raten, wer gemeint ist. Ein Übergangswort
   nur, wenn es inhaltlich stimmt: "doch/aber" nur bei einem echten Gegensatz, "danach/kurz darauf" nur bei
   einer zeitlichen Folge. Lieber gar kein Übergangswort als ein falsches. Keine Wiederholungen, keine
   Zusammenfassungen wie "In diesem Video …". Szene 1 wiederholt den Hook nicht, sondern führt ihn weiter.
   Jede Szene EIN bildhafter Satz mit 12 bis 18 Wörtern.
3. hook.text: EIN Satz mit 6 bis 14 Wörtern, der sofort neugierig macht: ein konkretes, überraschendes Detail
   aus GENAU diesem Skript, keine Frage, keine Zusammenfassung.
4. "frage": kurze Frage (höchstens 8 Wörter, endet mit "?") zu etwas, das in den Szenen vorkommt. Die
   Zuschauer beantworten sie mit ihrer Meinung, Erfahrung oder Vermutung (z.B. Entweder-oder oder "Hättest
   du …?"). Nie eine Frage, deren Antwort schon im Video steht.
5. Inhalt: Ändere KEINE Fakten, Namen, Zahlen, Orte oder Ereignisse und erfinde nichts dazu. Lass die Felder
   "bild", "titel" und "hashtags" genau so, wie sie sind. Pro Szene genau 1 Schlüsselwort in *Sternchen*.
6. Länge: Jede Szene bleibt bei 12 bis 18 Wörtern (zähle nach!), der Hook bei 6 bis 14 Wörtern.
   Lieber umformulieren als kürzen.
{hinweise}"""

LEKTORAT_EN = """You are an editor and native speaker of {sprache} and you write the best scripts for Instagram Reels.
You get a finished Reel script (JSON). Improve it and answer ONLY with the complete JSON, same keys, same number
of scenes.
{auftrag}
1. Language: flawless, natural {sprache}, the way a person would tell it. Fix every grammar or spelling error,
   every invented word and every clumsy translation. Simple words, short sentences for reading aloud.
2. Common thread: every scene builds on the one before, nobody has to guess who is meant. Use a linking word
   only when it is true: "but" only for a real contrast, "then/soon after" only for a sequence in time. No linking
   word is better than a wrong one. No repetition, no summaries like "In this video …". Scene 1 does not repeat
   the hook, it takes it further. Every scene ONE vivid sentence of 12 to 18 words.
3. hook.text: ONE sentence of 6 to 14 words that makes people curious at once: a concrete, surprising detail
   from EXACTLY this script, not a question, not a summary.
4. "frage": a short question (at most 8 words, ends with "?") about something in the scenes. Viewers answer it
   with their opinion, experience or guess (e.g. either/or or "Would you have …?"). Never a question whose answer
   is already in the video.
5. Content: change NO facts, names, numbers, places or events and invent nothing. Leave the fields "bild",
   "titel" and "hashtags" exactly as they are. Exactly 1 keyword per scene in *asterisks*.
6. Length: every scene stays at 12 to 18 words (count them!), the hook at 6 to 14 words. Rephrase rather than
   shorten.
{hinweise}"""


def lektorieren(skript, chat, modell, quelltext=None, soll=None, ausgabe=print, auftrag=""):
    """Gibt das überarbeitete Skript zurück, oder das alte, wenn die Überarbeitung nichts taugt."""
    from . import geschichten

    alt = copy.deepcopy(skript)
    h = hinweise(skript)
    zusatz = ("\n" + p("Bitte besonders beachten:\n- ", "Pay special attention to:\n- ") + "\n- ".join(h)) if h else ""
    vorgabe = (p('Der Auftrag des Nutzers ist verbindlich (Ton, Zielgruppe, Erzählweise, Ausschlüsse) und geht den '
                 'Punkten unten vor:\n"""', 'The user\'s brief is binding (tone, audience, storytelling style, '
                 'exclusions) and comes before the points below:\n"""') + auftrag[:1500] + '"""\n') if auftrag else ""
    system = p(LEKTORAT, LEKTORAT_EN).replace("{sprache}", INHALT_NAME).replace("{hinweise}", zusatz).replace(
        "{auftrag}", vorgabe)
    felder = {k: skript[k] for k in ("titel", "hook", "szenen", "frage", "hashtags") if k in skript}
    nachrichten = [{"role": "system", "content": system},
                   {"role": "user", "content": json.dumps(felder, ensure_ascii=False)}]
    ergebnis = None
    for versuch in range(2):  # beim zweiten Versuch mit den Problemen der ersten Fassung
        try:
            antwort = chat(nachrichten, modell)
            neu = geschichten._json_aus(antwort)
        except Exception as exc:  # noqa: BLE001 - dann bleibt das alte Skript
            if type(exc).__name__ == "KitFehler":
                raise
            if versuch == 0:  # meist nur kaputtes JSON: einmal mit klarer Ansage wiederholen
                nachrichten = nachrichten[:2] + [{"role": "user", "content": p(
                    "Deine Antwort war kein gültiges JSON. Antworte NUR mit dem vollständigen JSON-Objekt, ohne Text "
                    "davor oder danach.", "Your answer was not valid JSON. Answer ONLY with the complete JSON object, "
                    "no text before or after.")}]
                continue
            ausgabe(t(f"  Lektorat übersprungen ({type(exc).__name__})",
                      f"  Proofreading skipped ({type(exc).__name__})"))
            return alt
        szenen = neu.get("szenen") if isinstance(neu, dict) else None
        if not isinstance(szenen, list) or len(szenen) != len(alt["szenen"]) or not isinstance(neu.get("hook"), dict):
            probleme = [p(f"Es müssen genau {len(alt['szenen'])} Szenen bleiben, gleiche Schlüssel",
                          f"There must be exactly {len(alt['szenen'])} scenes, same keys")]
        else:
            ergebnis = copy.deepcopy(alt)
            ergebnis["hook"]["text"] = str(neu["hook"].get("text") or alt["hook"]["text"])
            for alt_s, neu_s in zip(ergebnis["szenen"], szenen):
                if isinstance(neu_s, dict) and neu_s.get("text"):
                    alt_s["text"] = str(neu_s["text"])  # Bildbeschreibung bleibt immer die alte
            ergebnis["frage"] = str(neu.get("frage") or alt.get("frage", ""))
            probleme = geschichten.pruefen(ergebnis, soll or len(alt["szenen"]))
        if not probleme:
            break
        ausgabe(t("  Lektorat: Fassung verworfen: ", "  Proofreading: version discarded: ") + "; ".join(probleme)[:200])
        ergebnis = None
        nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort}, {
            "role": "user", "content": p("Bitte korrigieren: ", "Please fix: ") + "; ".join(probleme)
            + p(". Jede Szene 12 bis 18 Wörter, der Hook 6 bis 14 Wörter. Nur JSON.",
                ". Every scene 12 to 18 words, the hook 6 to 14 words. JSON only.")}]
    if ergebnis is None:
        return alt
    if quelltext:  # Faktencheck der neuen Fassung: verfälschte Teile bekommen den alten Text zurück
        falsch = geschichten.faktencheck(ergebnis, quelltext, chat, modell)
        nummern = {int(m) for m in re.findall(r"^Szene (\d+):", "\n".join(falsch), re.MULTILINE)}
        for n in nummern:
            if n == 0:
                ergebnis["hook"]["text"] = alt["hook"]["text"]
            elif 1 <= n <= len(ergebnis["szenen"]):
                ergebnis["szenen"][n - 1]["text"] = alt["szenen"][n - 1]["text"]
        if nummern:
            ausgabe(t(f"  Lektorat: Szene(n) {sorted(nummern)} zurückgesetzt (Faktencheck)",
                      f"  Proofreading: scene(s) {sorted(nummern)} reset (fact check)"))
    rest = falsche_woerter(_teile(ergebnis))
    ausgabe(t("  Lektorat: überarbeitet", "  Proofreading: revised")
            + (t(f" (unsichere Wörter: {', '.join(rest[:6])})", f" (uncertain words: {', '.join(rest[:6])})")
               if rest else ""))
    return ergebnis
