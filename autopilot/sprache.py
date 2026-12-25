"""Sprachen des Kits.

Zwei verschiedene Dinge:
- Kit-Sprache (`sprache:` / `language:`): Deutsch ("de") oder Englisch ("en"). Davon hängen Meldungen im Log,
  die Einstellungsdatei und die Ordnernamen ab.
- Inhaltssprache (`inhaltssprache:` / `content_language:`): in welcher Sprache gepostet wird (Texte, Sprecher,
  Untertitel, Captions, Hashtags, Wikipedia). Ohne Angabe = Kit-Sprache. Möglich: siehe INHALTSSPRACHEN.

Beides wird beim Start einmal gelesen, damit auch feste Texte (Konstanten) passen.
"""
import os
import re

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))


# Englische Kits heißen settings.yml, deutsche einstellungen.yml
DATEINAME = "settings.yml" if os.path.exists(os.path.join(ROOT, "settings.yml")) else "einstellungen.yml"

# Code → (englischer Name für die KI, deutscher Name, englischer Name zum Anzeigen)
INHALTSSPRACHEN = {
    "de": ("German", "Deutsch", "German"),
    "en": ("English", "Englisch", "English"),
    "es": ("Spanish", "Spanisch", "Spanish"),
    "fr": ("French", "Französisch", "French"),
    "it": ("Italian", "Italienisch", "Italian"),
    "pt": ("Portuguese", "Portugiesisch", "Portuguese"),
    "nl": ("Dutch", "Niederländisch", "Dutch"),
    "pl": ("Polish", "Polnisch", "Polish"),
    "tr": ("Turkish", "Türkisch", "Turkish"),
}
# Werte, die Nutzer statt des Codes schreiben könnten
_SPRACHWERTE = {"deutsch": "de", "german": "de", "englisch": "en", "english": "en", "spanisch": "es",
                "spanish": "es", "español": "es", "espanol": "es", "französisch": "fr", "franzoesisch": "fr",
                "french": "fr", "français": "fr", "francais": "fr", "italienisch": "it", "italian": "it",
                "italiano": "it", "portugiesisch": "pt", "portuguese": "pt", "português": "pt", "portugues": "pt",
                "niederländisch": "nl", "niederlaendisch": "nl", "dutch": "nl", "nederlands": "nl",
                "polnisch": "pl", "polish": "pl", "polski": "pl", "türkisch": "tr", "tuerkisch": "tr",
                "turkish": "tr", "türkçe": "tr", "turkce": "tr"}


def sprachcode(wert):
    """'Spanisch', 'es', 'es-AR' -> 'es'. Unbekanntes bleibt wie es ist (die Prüfung meldet es)."""
    w = str(wert or "").strip().strip("\"'").lower()
    if not w:
        return ""
    return _SPRACHWERTE.get(w, w.split("-")[0].split("_")[0])


def _aus_datei(schluessel):
    try:
        with open(os.path.join(ROOT, DATEINAME), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(r"(?:" + schluessel + r")\s*:\s*[\"']?([^\"'#\n]*)", zeile)
                if m and m.group(1).strip():
                    return m.group(1).strip()
    except OSError:
        pass
    return None


SPRACHE = (os.environ.get("KIT_SPRACHE") or sprachcode(_aus_datei("sprache|language"))
           or ("en" if DATEINAME == "settings.yml" else "de")).lower()
if SPRACHE not in ("de", "en"):
    SPRACHE = "de"
EN = SPRACHE == "en"

INHALT = sprachcode(os.environ.get("KIT_INHALT") or _aus_datei("inhaltssprache|content_language")) or SPRACHE
INHALT_UNBEKANNT = "" if INHALT in INHALTSSPRACHEN else INHALT  # meldet einstellungen.pruefen
if INHALT not in INHALTSSPRACHEN:
    INHALT = SPRACHE
INHALT_DE = INHALT == "de"
INHALT_NAME = INHALTSSPRACHEN[INHALT][0]  # "Spanish" (für die KI)
WIKI = INHALT  # Sprache für Wikipedia, Wikiquote, Wikisource, Wikivoyage
SPRACHNAME = INHALTSSPRACHEN[INHALT][1] if not EN else INHALTSSPRACHEN[INHALT][2]


def t(de, en):
    """Meldung in der Kit-Sprache. Englische Texte nennen die Datei settings.yml."""
    if not EN:
        return de
    return en.replace("einstellungen-vorlage.yml", "settings-template.yml").replace("einstellungen.yml",
                                                                                     "settings.yml")


def ordner(de, en):
    """Ordnername: englische Kits haben englische Ordner (z.B. media statt medien)."""
    if os.path.isdir(os.path.join(ROOT, en)) and not os.path.isdir(os.path.join(ROOT, de)):
        return en
    return en if EN and not os.path.isdir(os.path.join(ROOT, de)) else de


def c(de, en, **werte):
    """Text, der im Post landet (Caption, Untertitel, Sprecher), in der Inhaltssprache.
    Für weitere Sprachen steht die Übersetzung des englischen Texts in uebersetzungen.py.
    Platzhalter wie {name} werden erst nach dem Übersetzen mit werte gefüllt."""
    if INHALT_DE:
        text = de
    elif INHALT == "en":
        text = en
    else:
        from .uebersetzungen import TEXTE

        text = TEXTE.get(INHALT, {}).get(en, en)
    return text.format(**werte) if werte else text


# Formulierungen in den englischen KI-Anweisungen, die die Ausgabesprache nennen.
# Bildbeschreibungen ("bild") bleiben immer englisch, darum stehen "IN ENGLISH"/"in English" hier nicht.
_SPRACHSTELLEN = (
    ("an English-language", "a {n}-language"), ("English-language", "{n}-language"),
    ("Reels in English.", "Reels in {n}."), ("modern, lively English", "modern, lively {n}"),
    ("natural English words", "natural {n} words"), ("fitting English hashtags", "fitting {n} hashtags"),
    ("well-known English wording", "well-known {n} wording"), ("write all values in English",
                                                               "write all values in {n}"),
    ("ENGLISH Wikipedia", "{N} Wikipedia"), ("well-known English title", "well-known {n} title"),
    ("international English", "{n}"), ("lowercase English", "lowercase {n}"),
    ("Parts are not in English. Write EVERYTHING in English", "Parts are not in {n}. Write EVERYTHING in {n}"),
    ("The sentence is not in English. Write it in English.", "The sentence is not in {n}. Write it in {n}."),
    ("still write in ENGLISH", "still write in {N}"), ("Reels in English", "Reels in {n}"),
)


def p(de, en):
    """KI-Anweisung: deutsch für deutsche Inhalte, sonst englisch, auf die Inhaltssprache umgestellt."""
    if INHALT_DE:
        return de
    if INHALT == "en":
        return en
    for alt, neu in _SPRACHSTELLEN:
        en = en.replace(alt, neu.replace("{n}", INHALT_NAME).replace("{N}", INHALT_NAME.upper()))
    return en


def ausgabesprache_regel():
    """Zusatz für jeden KI-Auftrag: in welcher Sprache die Texte für Instagram geschrieben werden."""
    if INHALT_DE:
        return ""
    if INHALT == "en":
        return ("\n\nOUTPUT LANGUAGE: ENGLISH. Every text you write for Instagram (titles, hooks, scenes, questions, "
                "captions, quotes, facts, hashtags) must be in natural, simple international English. Image "
                "descriptions (\"bild\") stay in English. Never output German sentences.")
    n = INHALT_NAME
    return (f"\n\nOUTPUT LANGUAGE: {n.upper()}. The instructions are in English, but every text you write for "
            f"Instagram (titles, hooks, scenes, questions, captions, quotes, facts, hashtags) must be in natural, "
            f"correct, simple {n}, as a native speaker would say it. Only the image descriptions (\"bild\") stay "
            f"in English. Never output English or German sentences in the other fields.")


# Häufige Funktionswörter: verraten, ob ein Satz in der falschen Sprache geschrieben ist.
FUNKTIONSWOERTER = {
    "en": {"the", "and", "were", "with", "when", "of", "from", "yet", "already", "has", "have", "been", "its", "it",
           "is", "are", "they", "their", "this", "that", "which", "including", "ensuring", "often", "visit",
           "experience", "first", "protected", "found", "added", "list", "life", "lakeside", "thick", "long",
           "years", "ago", "as", "by"},
    "de": {"der", "das", "und", "ist", "nicht", "ein", "eine", "einen", "mit", "von", "zu", "auf", "für",
           "sich", "auch", "wird", "wurde", "sind", "über", "bei", "aus", "dem", "des", "im", "wenn",
           "noch", "nur", "oder", "aber", "doch", "wie", "dass", "ich", "du", "wir", "ihr", "sein", "seine"},
    "es": {"el", "la", "los", "las", "y", "que", "es", "en", "un", "una", "por", "con", "para", "del", "se", "no",
           "su", "al", "lo", "como", "pero", "sus", "le", "ya", "o", "este", "esta", "fue", "muy", "sin", "sobre",
           "a", "de", "e", "u", "ni", "hay", "son"},
    "fr": {"le", "la", "les", "et", "est", "un", "une", "des", "du", "en", "que", "qui", "dans", "pour", "pas",
           "sur", "au", "avec", "ce", "il", "elle", "son", "sa", "ses", "mais", "ou", "plus", "par", "nous",
           "vous", "de", "à", "y", "ne", "se", "sont", "été", "a"},
    "it": {"il", "lo", "la", "i", "gli", "le", "e", "è", "un", "una", "di", "da", "in", "con", "su", "per", "che",
           "non", "del", "della", "dei", "al", "alla", "si", "ma", "o", "come", "sono", "suo", "sua", "a", "ha",
           "nel", "nella"},
    "pt": {"o", "a", "os", "as", "e", "é", "um", "uma", "de", "do", "da", "dos", "das", "em", "no", "na", "que",
           "não", "com", "por", "para", "se", "mas", "ou", "como", "seu", "sua", "foi", "são", "ao", "à", "mais"},
    "nl": {"de", "het", "een", "en", "is", "van", "in", "op", "met", "niet", "dat", "die", "zijn", "voor", "te",
           "er", "maar", "ook", "als", "aan", "bij", "door", "naar", "werd", "was", "hij", "zij", "ze", "wat"},
    "pl": {"i", "w", "na", "z", "się", "nie", "to", "jest", "że", "do", "jak", "ale", "o", "od", "po", "za",
           "co", "jego", "jej", "ich", "był", "była", "są", "lub", "ten", "ta", "tak", "przez", "dla"},
    "tr": {"ve", "bir", "bu", "da", "de", "için", "ile", "çok", "gibi", "ama", "daha", "olarak", "olan", "ne",
           "o", "en", "her", "ki", "mı", "mi", "ya", "veya", "kadar", "sonra", "şey", "değil", "var", "yok"},
}


def falsche_sprache(text, sprache=None):
    """True, wenn ein Satz offensichtlich (teilweise) in einer anderen Sprache geschrieben ist als in der
    Inhaltssprache. KI-Modelle rutschen fast immer ins Englische oder in die Sprache ihrer Quelle (Deutsch,
    Englisch) ab, darum wird nach diesen beiden gesucht."""
    ziel = sprache or INHALT
    woerter = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", str(text).lower())
    eigene = FUNKTIONSWOERTER.get(ziel, set())
    fremd = set()
    for code in ("en", "de"):
        if code != ziel:
            fremd |= FUNKTIONSWOERTER[code]
    fremd -= eigene  # Wörter, die es in beiden Sprachen gibt ("in", "a", "die" im Niederländischen …)
    treffer = sum(w in fremd for w in woerter)
    if ziel in ("en", "de"):
        return treffer >= 2
    # in anderen Sprachen erst melden, wenn die fremden Wörter überwiegen
    return treffer >= 2 and treffer > sum(w in eigene for w in woerter) / 2


# Für Bildbeschreibungen, die immer englisch sein müssen: kurze Wörter zählen hier mit
ENGLISCH_KURZ = {"a", "an", "the", "of", "with", "in", "on", "at", "and", "under", "from", "by", "near", "over",
                 "behind", "into", "through", "his", "her", "their", "its", "is", "are", "while", "holding",
                 "wearing", "standing", "sitting", "walking", "looking"}
FREMD_KURZ = {"la", "el", "los", "las", "un", "una", "con", "del", "de", "en", "le", "les", "des", "du", "une",
              "avec", "dans", "sur", "il", "lo", "gli", "nella", "nel", "della", "di", "da", "uma", "um", "com",
              "no", "na", "het", "een", "met", "op", "w", "z", "na", "ve", "bir", "ile", "der", "die", "das", "ein",
              "eine", "mit", "im", "am", "auf", "vor", "und", "einem", "einer"}


def nicht_englisch(text):
    """True, wenn ein Text, der englisch sein muss (Bildbeschreibung), in einer anderen Sprache geschrieben ist."""
    woerter = re.findall(r"[^\W\d_]+", str(text).lower())
    eng = sum(w in ENGLISCH_KURZ or w in FUNKTIONSWOERTER["en"] for w in woerter)
    fremd = sum(w in FREMD_KURZ for w in woerter) + sum(
        any(w in ws for c, ws in FUNKTIONSWOERTER.items() if c != "en") and w not in FUNKTIONSWOERTER["en"]
        and w not in ENGLISCH_KURZ and w not in FREMD_KURZ for w in woerter)
    return fremd >= 2 and fremd > eng

