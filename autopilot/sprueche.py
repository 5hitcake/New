"""Sprüche für Zitat-Posts und Medien-Reels.

Drei Quellen (einstellungen.yml → texte → quelle):
- "datei":  aus inhalte/posts.csv (mitgeliefert oder eigene Sprüche)
- "ki":     eine Text-KI schreibt jeden Tag einen neuen Spruch zum Thema (Cloudflare kostenlos,
            optional Claude). Bereits gepostete Sprüche werden nicht wiederholt.
- "zitate": echte Zitate mit Quelle. Die KI wählt nur aus, sie erfindet nichts. Bei Bibelversen
            kommt der Wortlaut immer aus der beiliegenden Bibel (Lutherbibel 1912 bzw. World English Bible).
"""
import re

from . import inhalte
from .einstellungen import KitFehler
from .sprache import INHALT, ausgabesprache_regel, c, p, t

SYSTEM = """Du schreibst die Texte für Bild-Posts eines deutschsprachigen Instagram-Accounts.

Auftrag des Nutzers (verbindlich, geht allen Regeln vor außer der Länge):
«{beschreibung}»
Thema: {thema}
Ton: {stil}

Regeln:
- Was für Texte das sind (Spruch, Tipp, Frage, Gedanke, Witz, Zitat-artiger Satz …), bestimmt der Auftrag.
- Keine erfundenen Zahlen, Rekorde, Jahreszahlen oder Tatsachenbehauptungen (dafür gibt es die Quelle "Fakten").
- Ein eigener, neu formulierter kurzer Text, der genau zum Auftrag passt. 6 bis 22 Wörter, höchstens 150 Zeichen.
- Kein Zitat einer realen Person, kein Autor, keine Anführungszeichen, keine Emojis, keine Hashtags im Text.
- Muss als Bild ohne weitere Erklärung verständlich sein.
- Konkret statt Floskel: keine Allerweltssätze, die auf jeden Account passen würden ("Du schaffst das",
  "Glaub an dich", "Gib niemals auf"). Nimm eine konkrete Situation, ein Bild oder eine überraschende Wendung
  aus dem Alltag der Zielgruppe, die man so noch nicht hundertmal gelesen hat.
  Jeder Text nennt mindestens ein greifbares Detail: einen Moment, einen Ort oder einen Gegenstand (z.B. "der
  Wecker um 6", "die letzte Treppenstufe", "der Muskelkater am Dienstag").
- Nichts Beleidigendes, keine Gesundheits- oder Finanzversprechen.
- Nicht ähnlich zu den bisherigen Sprüchen.

Antworte NUR mit JSON: {{"text": "...", "kategorie": "ein Wort", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "englische Bildbeschreibung passend zum Text, 10 bis 20 Wörter, ohne Text im Bild, keine realen Personen"}}
Die hashtags: 4 bis 6 passende deutsche Hashtags, klein geschrieben."""

SYSTEM_ZITATE = """Du wählst für einen deutschsprachigen Instagram-Account jeden Tag ein ECHTES Zitat aus.

Auftrag des Nutzers (verbindlich):
«{beschreibung}»
Thema: {thema}
Ton: {stil}

Regeln:
- Das Zitat muss genau zum Auftrag passen: von Personen, Werken oder Sprichwörtern, die der Auftrag verlangt
  oder die zu ihm passen.
- Nur echte, sicher belegte Texte. Nichts erfinden, nichts umformulieren, keine Zitate zuschreiben, bei
  denen du unsicher bist.
{bibel_regel}- Andere Zitate: nur von Personen, die vor mehr als 70 Jahren gestorben sind, oder bekannte Sprichwörter.
  Name in "autor" (bei Sprichwörtern: "Sprichwort"), Text in der bekannten deutschen Fassung.
- Höchstens 25 Wörter, kurze Zitate wirken auf Bildern am besten. Wähle Texte, die allein, ohne Zusammenhang, verständlich und berührend sind.
- Abwechslungsreich, nicht ähnlich zu den bisherigen.

Antworte NUR mit JSON: {{"text": "...", "stelle": "Fundstelle (z.B. Werk) oder leer", "autor": "Name oder leer",
 "kategorie": "ein Wort", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "englische Bildbeschreibung passend zum Text, 10 bis 20 Wörter, ohne Text im Bild, keine realen Personen"}}
Die hashtags: 4 bis 6 passende deutsche Hashtags, klein geschrieben."""

SYSTEM_FAKTEN = """Du schreibst für einen deutschsprachigen Instagram-Account jeden Tag EINEN überraschenden Fakt
für ein Bild.

Beschreibung des Accounts: {beschreibung}
Ton: {stil}

WICHTIGSTE REGEL: Der Fakt stammt ausschließlich aus diesem Text ("{artikel}"). Zahlen, Namen
und Daten genau wie im Artikel. Nichts dazuerfinden, nichts runden, was nicht gerundet ist.

Artikel:
{text}

Regeln: 6 bis 22 Wörter, ein ganzer Satz, überraschend oder staunenswert. Der Satz muss ohne jeden
Zusammenhang verständlich sein: Nenne das Thema im Satz (z.B. "Der Urvogel Archaeopteryx ..." statt "Bis heute
folgten ..."). Kein Fachjargon, keine Inventarnummern.
Antworte NUR mit JSON: {{"text": "...", "kategorie": "ein Wort", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "englische Bildbeschreibung passend zum Fakt, 10 bis 20 Wörter, ohne Text im Bild, keine realen Personen"}}"""

SYSTEM_EN = """You write the texts for image posts of an English-language Instagram account.

The user's brief (binding, comes before all rules except length):
«{beschreibung}»
Topic: {thema}
Tone: {stil}

Rules:
- What kind of texts these are (saying, tip, question, thought, joke, quote-like line …) is decided by the brief.
- No invented numbers, records, years or factual claims (there is the "facts" source for that).
- An original, freshly worded short text that fits the brief exactly. 6 to 22 words, at most 150 characters.
- No quote of a real person, no author, no quotation marks, no emojis, no hashtags in the text.
- Must be understandable as an image without any further explanation.
- Specific, not a cliché: no generic lines that would fit any account ("You can do it", "Believe in yourself",
  "Never give up"). Use a concrete situation, image or surprising twist from the target audience's everyday life
  that people have not read a hundred times.
  Every text names at least one tangible detail: a moment, a place or an object (e.g. "the 6 a.m. alarm",
  "the last step of the stairs", "Tuesday's sore legs").
- Nothing offensive, no health or financial promises.
- Not similar to the previous texts.

Answer ONLY with JSON: {{"text": "...", "kategorie": "one word", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "image description in English matching the text, 10 to 20 words, no text in the image, no real people"}}
The hashtags: 4 to 6 fitting English hashtags, lowercase."""

SYSTEM_ZITATE_EN = """Every day you pick ONE REAL quote for an English-language Instagram account.

The user's brief (binding):
«{beschreibung}»
Topic: {thema}
Tone: {stil}

Rules:
- The quote must fit the brief exactly: by people, works or proverbs the brief asks for or that fit it.
- Only real, well-documented texts. Invent nothing, reword nothing, do not attribute quotes you are unsure about.
{bibel_regel}- Other quotes: only from people who died more than 70 years ago, or well-known proverbs.
  Name in "autor" (for proverbs: "Proverb"), text in its well-known English wording.
- At most 25 words; short quotes work best on images. Choose texts that are understandable and moving on their
  own, without context.
- Varied, not similar to the previous ones.

Answer ONLY with JSON: {{"text": "...", "stelle": "source reference (e.g. work) or empty", "autor": "name or empty",
 "kategorie": "one word", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "image description in English matching the text, 10 to 20 words, no text in the image, no real people"}}
The hashtags: 4 to 6 fitting English hashtags, lowercase."""

SYSTEM_FAKTEN_EN = """Every day you write ONE surprising fact for an image for an English-language Instagram account.

Account description: {beschreibung}
Tone: {stil}

MOST IMPORTANT RULE: the fact comes exclusively from this text ("{artikel}"). Numbers, names and dates exactly as
in the article. Invent nothing, do not round anything that is not rounded.

Article:
{text}

Rules: 6 to 22 words, one complete sentence, surprising or amazing. The sentence must be understandable without
any context: name the subject in the sentence (e.g. "The early bird Archaeopteryx ..." instead of "To this day
...") . No jargon, no inventory numbers. If the article is in another language, translate the fact accurately.
Answer ONLY with JSON: {{"text": "...", "kategorie": "one word", "hashtags": ["#...", "#...", "#...", "#..."],
 "bild": "image description in English matching the fact, 10 to 20 words, no text in the image, no real people"}}"""

def _ohne_bibel():
    from . import bibel

    if bibel.VERFUEGBAR:
        return ""
    return ("\nBible verses are NOT possible for this account (no free Bible text in this language): never choose "
            "Bible verses, leave \"stelle\" empty.")


SYSTEM = p(SYSTEM, SYSTEM_EN) + ausgabesprache_regel()
SYSTEM_ZITATE = p(SYSTEM_ZITATE, SYSTEM_ZITATE_EN) + ausgabesprache_regel()


def bibel_regel(beschreibung):
    """Bibelverse kommen nur in die Anweisung, wenn der Auftrag von Glauben handelt (themenneutral sonst)."""
    from . import bibel, geschichten

    if not geschichten.glaubensthema(beschreibung):
        return ""
    if not bibel.VERFUEGBAR:
        return _ohne_bibel().strip() + "\n"
    return p("- Bibelverse: trage in \"stelle\" die genaue Stelle ein, am besten 1 Vers, höchstens 2. Der Wortlaut "
             "wird automatisch aus der Lutherbibel 1912 übernommen.\n",
             "- Bible verses: put the exact reference in \"stelle\", ideally 1 verse, at most 2. The wording is taken "
             "automatically from the World English Bible.\n")
SYSTEM_FAKTEN = p(SYSTEM_FAKTEN, SYSTEM_FAKTEN_EN) + ausgabesprache_regel()

MERKEN = 400


SPRICHWORT = ("sprichwort", "volksmund", "deutsches sprichwort", "redensart", "proverb", "english proverb",
              "saying", "old saying", "folk saying", "refrán", "refran", "proverbio", "dicho", "proverbe", "dicton",
              "provérbio", "proverbio popolare", "ditado", "spreekwoord", "gezegde", "przysłowie", "atasözü")
# Wikiquote-Seite mit Sprichwörtern je Inhaltssprache
SPRICHWORT_SEITE = {"de": "Deutsche Sprichwörter", "en": "English proverbs", "es": "Refranes en español",
                    "fr": "Proverbes français", "it": "Proverbi italiani", "pt": "Provérbios portugueses",
                    "nl": "Nederlandse spreekwoorden", "pl": "Przysłowia polskie",
                    "tr": "Türk atasözleri"}.get(INHALT, "English proverbs")
SPRICHWORT_NAME = c("Sprichwort", "Proverb")
# Englisch nur am Satzanfang: "its"/"there are" sind in normalen Sätzen üblich
# Sätze, die ohne Zusammenhang unverständlich sind (nur Deutsch und Englisch geprüft)
DEIKTISCH = {"en": re.compile(r"^(here|back then|this|these|those|that|there(?!\s+(?:is|are|was|were|have|has|had|"
                              r"may|might|could|would|will|lived|existed|exist|live)\b))\b", re.IGNORECASE),
             "de": re.compile(r"\b(dort|hier|damals|diese[rsmn]?|deren|dessen)\b", re.IGNORECASE)}.get(INHALT)
PRONOMEN = {"en": ("he", "she", "it", "they", "his", "her", "its", "their"),
            "de": ("er", "sie", "es", "ihr", "sein", "seine")}.get(INHALT, ())


def _wikiquote(text, autor, http):
    """Belegten Wortlaut von Wikiquote holen. Gibt (text, autor) zurück oder wirft ValueError mit
    einer Auswahl echter Zitate, aus der die KI neu wählen soll."""
    import requests

    from . import wikimedia

    seite = SPRICHWORT_SEITE if autor.lower() in SPRICHWORT else autor
    try:
        status, wert, titel = wikimedia.zitat_pruefen(text, seite, http)
    except (KitFehler, requests.RequestException) as exc:
        print(t(f"  Wikiquote nicht erreichbar ({type(exc).__name__}), Zitat ungeprüft übernommen",
                f"  Wikiquote not reachable ({type(exc).__name__}), quote used unchecked"))
        return text, autor
    if status == "ok":
        return wert, (SPRICHWORT_NAME if autor.lower() in SPRICHWORT else titel)
    if status == "falsch":
        auswahl = "\n- ".join(wert)
        raise ValueError(p(
            f"Dieses Zitat ist auf Wikiquote für {titel} nicht belegt (oder falsch zugeschrieben). "
            f"Wähle WÖRTLICH eines dieser belegten Zitate von {titel} (oder eine andere Person):\n- {auswahl}",
            f"This quote is not documented on Wikiquote for {titel} (or misattributed). "
            f"Pick one of these documented quotes by {titel} WORD FOR WORD (or another person):\n- {auswahl}"))
    raise ValueError(p(f"Zu \"{autor}\" gibt es auf Wikiquote keine belegten Zitate. Wähle ein bekanntes Zitat "
                       "einer bekannten Person, das zum Auftrag passt.",
                       f"Wikiquote has no documented quotes for \"{autor}\". Pick a well-known quote by a "
                       "well-known person that fits the brief."))


def _bibel_gemeint(autor, daten):
    """Steht im Feld autor eine Bibelstelle ("Psalm 23,1")? Nur dann, wenn es nicht einfach ein Name ist."""
    return bool(re.search(r"\d", autor))


def _pruefen(daten, zitat=False, http=None):
    text = re.sub(r"\s+", " ", str(daten.get("text", ""))).strip().strip('"„“”').strip()
    autor = ""
    if zitat:
        from . import bibel

        stelle = str(daten.get("stelle") or "").strip()
        autor_feld = str(daten.get("autor") or "")
        if not bibel.stelle_lesen(stelle):  # "stelle" kann auch ein Werk sein; Bibelstellen erkennt das Kit
            stelle = autor_feld if bibel.stelle_lesen(autor_feld) and _bibel_gemeint(autor_feld, daten) else ""
        if stelle and not bibel.VERFUEGBAR:
            raise ValueError("Bible verses are not possible in this language. Pick a quote by a person or a "
                             "proverb instead, \"stelle\" empty.")
        if stelle:
            echt = bibel.wortlaut(stelle, text)
            if not echt:
                raise ValueError(p(f"Bibelstelle {stelle} gibt es nicht, bitte eine andere wählen",
                                   f"Bible reference {stelle} does not exist, please choose another one"))
            autor, text = echt
        else:
            autor = re.sub(r"\s+", " ", str(daten.get("autor") or "")).strip().lstrip("—–- ").strip()[:60]
            if not autor:
                raise ValueError(p("autor fehlt (Name oder 'Sprichwort')", "autor is missing (name or 'Proverb')"))
            text, autor = _wikiquote(text, autor, http)
            text = text.strip().strip('"„“”').strip()
    grenze = (30, 200) if zitat else (26, 170)
    if not 3 <= len(text.split()) <= grenze[0] or len(text) > grenze[1]:
        raise ValueError(p(f"Text hat die falsche Länge ({len(text.split())} Wörter), bitte kürzer",
                           f"The text has the wrong length ({len(text.split())} words), please shorter"))
    if "#" in text:
        raise ValueError(p("Hashtags im Text", "hashtags in the text"))
    tags = []
    for tag in daten.get("hashtags") or []:
        tag = "#" + re.sub(r"[^\wäöüß]", "", str(tag).lower())
        if len(tag) > 2 and tag not in tags:
            tags.append(tag)
    return {"id": inhalte.eintrag_id(text), "text": text, "autor": autor,
            "kategorie": str(daten.get("kategorie", "")).strip()[:30], "hashtags": tags[:6], "ki": True,
            "bild": re.sub(r"\s+", " ", str(daten.get("bild", ""))).strip()[:300]}


def fakt(cfg, verlauf, chat=None, http=None, zufall=None):
    """Ein Fakt aus einem passenden Wikipedia-Artikel, mit Faktencheck. Quelle steht im Bild."""
    import random as _random

    from . import geschichten

    zufall = zufall or _random
    tx = cfg["texte"]
    g = {"beschreibung": cfg.get("beschreibung") or tx["thema"], "thema": tx["thema"], "text_ki": tx["text_ki"]}
    benutzt = verlauf.get("fakten_artikel", [])
    eigene = tx["quelle"] == "eigene_quellen"
    if eigene:
        from . import eigene_quellen

        frei = {b.removeprefix("quelle:") for b in benutzt if b.startswith("quelle:")}
        artikel_liste = []
        for _ in range(3):
            name, text, kennung = eigene_quellen.naechster_abschnitt(frei)
            frei.add(kennung)
            artikel_liste.append((f"quelle:{kennung}", eigene_quellen.anzeigename(name), text))
        vorschlaege = []
    else:
        vorschlaege = geschichten.ideen(g, "wikipedia", benutzt, chat, n=8, zufall=zufall)
        artikel_liste = None
    if chat is None:
        modelle, chat = ((["claude"], lambda n, _m: geschichten._claude_chat(n)) if tx["text_ki"] == "claude"
                         else (geschichten.textmodelle(), geschichten._cf_oder_pollinations))
    else:
        modelle = ["test"]
    gesehen = {inhalte.eintrag_id(x) for x in verlauf.get("ki_sprueche", [])}
    fehler = []
    def artikel_reihe():
        if artikel_liste is not None:
            yield from artikel_liste
            return
        for idee in vorschlaege[:3]:
            a = geschichten._wissensartikel(str(idee["titel"]).strip(), http or geschichten.HTTP)
            if a and a[1] not in benutzt:
                yield a[1], a[1], a[2]

    for merk, anzeige, quelltext in artikel_reihe():
        a = (merk, anzeige, quelltext)
        system = SYSTEM_FAKTEN.format(beschreibung=g["beschreibung"],
                                      stil=tx["stil"] or p("staunend, einfach", "amazed, simple"),
                                      artikel=a[1], text=a[2][:7000])
        nachrichten = [{"role": "system", "content": system},
                       {"role": "user", "content": p("Schreibe den Fakt.", "Write the fact.")}]
        for modell in [m for m in modelle[:2] for _ in range(2)]:
            try:
                antwort = chat(nachrichten, modell)
                eintrag = _pruefen(geschichten._json_aus(antwort))
            except KitFehler:
                raise
            except Exception as exc:  # noqa: BLE001
                fehler.append(f"{modell}: {exc}")
                continue
            if geschichten.englisch(eintrag["text"]):
                fehler.append(f"{a[1]}: " + t("Englisch", "not English"))
                nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort}, {
                    "role": "user", "content": p("Der Satz ist englisch. Schreibe ihn auf Deutsch. Nur JSON.",
                                                 "The sentence is not in English. Write it in English. JSON only.")}]
                continue
            if (DEIKTISCH and DEIKTISCH.search(eintrag["text"].split(",")[0])) or eintrag["text"].split()[0].lower() in PRONOMEN:
                fehler.append(f"{a[1]}: " + t("ohne Zusammenhang unverständlich", "not understandable without context"))
                nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort}, {
                    "role": "user", "content": p(
                        "Der Satz ist ohne Zusammenhang nicht verständlich (dort, hier, er, diese …). Nenne das "
                        "Thema ausdrücklich im Satz. Nur JSON.",
                        "The sentence cannot be understood without context (there, here, he, this …). Name the "
                        "subject explicitly in the sentence. JSON only.")}]
                continue
            falsch = geschichten.faktencheck({"hook": {"text": eintrag["text"]}, "szenen": []}, a[2], chat, modell)
            if falsch or eintrag["id"] in gesehen:
                fehler.append(f"{a[1]}: " + (t("Faktencheck", "fact check") if falsch
                                              else p("Wiederholung", "repetition")))
                grund = (p("Das steht so nicht im Artikel: ", "The article does not say this: ") + "; ".join(falsch)
                         ) if falsch else p("Das gab es schon.", "This was already used.")
                nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort},
                                                 {"role": "user", "content": grund + p(
                                                     " Bitte einen anderen Fakt, nur aus dem Artikel. Nur JSON.",
                                                     " Please another fact, only from the article. JSON only.")}]
                continue
            q = c("Quelle", "Source")
            eintrag["autor"] = f"{q}: {a[1]}" if eigene else f"{q}: Wikipedia ({a[1]})"
            eintrag["fakten_artikel"] = a[0]
            return eintrag
    raise KitFehler(t("Gerade ließ sich kein geprüfter Fakt finden. Beim nächsten Lauf neuer Versuch. ",
                      "No checked fact could be found right now. The next run tries again. ")
                    + " | ".join(fehler[-3:]))


def ki_spruch(cfg, verlauf, chat=None, http=None):
    from . import geschichten

    tx = cfg["texte"]
    zitat = tx["quelle"] == "zitate"
    bisher = verlauf.get("ki_sprueche", [])
    gesehen = {inhalte.eintrag_id(s) for s in bisher}
    erster = (p("Wähle das erste Zitat.", "Pick the first quote.") if zitat
              else p("Schreibe den ersten Spruch.", "Write the first text."))
    nachrichten = [{"role": "system", "content": (SYSTEM_ZITATE if zitat else SYSTEM).format(
                        beschreibung=cfg.get("beschreibung") or tx["thema"], thema=tx["thema"],
                        bibel_regel=bibel_regel(cfg.get("beschreibung") or tx["thema"]),
                        stil=tx["stil"] or p("kurz, direkt, in der Du-Form", "short, direct, speaking to \"you\""))},
                   {"role": "user", "content": p("Bisherige Sprüche (nicht wiederholen):\n- ",
                                                 "Previous texts (do not repeat):\n- ")
                    + "\n- ".join(bisher[-60:]) if bisher else erster}]
    if chat is None:
        if tx["text_ki"] == "claude":
            modelle, chat = ["claude"], lambda n, _m: geschichten._claude_chat(n)
        else:
            modelle, chat = geschichten.textmodelle(), geschichten._cf_oder_pollinations
    else:
        modelle = ["test"]
    fehler = []
    korrigiert = False
    for modell in modelle:
        for _ in range(3):
            antwort = None
            try:
                antwort = chat(nachrichten, modell)
                eintrag = _pruefen(geschichten._json_aus(antwort), zitat, http)
            except KitFehler:
                raise
            except Exception as exc:  # noqa: BLE001 - nochmal bzw. nächstes Modell
                fehler.append(f"{modell}: {exc}")
                if "HTTP 4" in str(exc) and "429" not in str(exc):
                    break
                if isinstance(exc, ValueError) and antwort:
                    nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort},
                                                     {"role": "user", "content": p(f"Bitte korrigieren: {exc}. Nur JSON.",
                                                                                   f"Please fix: {exc}. JSON only.")}]
                continue
            if not zitat and not korrigiert:
                from . import lektorat

                falsch = lektorat.falsche_woerter([eintrag["text"]])
                if falsch:  # einmal um Korrektur bitten; danach gilt der Text (das Wörterbuch kennt nicht alles)
                    korrigiert = True
                    print(t("  Rechtschreibung prüfen: ", "  Checking spelling: ") + ", ".join(falsch))
                    nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort}, {
                        "role": "user", "content": p(
                            "Diese Wörter sind vermutlich falsch geschrieben oder erfunden: ",
                            "These words are probably misspelled or invented: ") + ", ".join(falsch) + p(
                            ". Korrigiere sie, falls nötig. Nur JSON.", ". Fix them if needed. JSON only.")}]
                    continue
            if eintrag["id"] in gesehen:
                fehler.append(f"{modell}: " + t("Wiederholung", "repetition"))
                nachrichten = nachrichten[:2] + [{"role": "assistant", "content": antwort},
                                                 {"role": "user", "content": p(
                                                     "Das gab es schon. Bitte ein anderes. Nur JSON.",
                                                     "This was already used. Please another one. JSON only.")}]
                continue
            return eintrag
    raise KitFehler(t("Die KI konnte gerade keinen Spruch schreiben (", "The AI could not write a text right now (")
                    + " | ".join(fehler[-2:])
                    + t("). Beim nächsten Lauf wird es erneut versucht.", "). The next run tries again."))


def naechster_spruch(cfg, verlauf, liste, eintraege=None, chat=None):
    """Nächster Spruch aus der Datei oder von der KI."""
    if cfg["texte"]["quelle"] in ("fakten", "eigene_quellen"):
        return fakt(cfg, verlauf, chat)
    if cfg["texte"]["quelle"] in ("ki", "zitate"):
        return ki_spruch(cfg, verlauf, chat)
    eintraege = eintraege or inhalte.posts_laden()
    return inhalte.naechster(eintraege, verlauf, liste, cfg["reihenfolge"])


def merken(verlauf, text, artikel=""):
    verlauf["ki_sprueche"] = (verlauf.get("ki_sprueche", []) + [text])[-MERKEN:]
    if artikel:
        verlauf["fakten_artikel"] = (verlauf.get("fakten_artikel", []) + [artikel])[-MERKEN:]
