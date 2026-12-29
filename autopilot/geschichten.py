"""Schreibt Reel-Skripte für gesprochene Reels. Quellen (einstellungen.yml → geschichten → quelle):

- wissen:         Tipps, Anleitungen und Fakten zu deinem Thema (für fast jeden Account passend)
- wikipedia:      wahre Geschichten, Fakten nur aus Wikipedia. Die KI schlägt passende Artikel vor.
- nacherzaehlung: bekannte überlieferte Geschichten nacherzählt (Bibel, Sagen, Märchen, Mythen, Fabeln).
                  Bibelgeschichten werden aus dem Originaltext der Lutherbibel 1912 erzählt.
- fiktion:        die KI erfindet die Geschichte frei zum Thema (wird als fiktiv gekennzeichnet)
- eigene_texte:   aus deinen eigenen Texten in inhalte/geschichten.txt

Eine Text-KI macht daraus ein Skript: Hook + Szenen + Frage an die Zuschauer, jede Szene mit
englischer Bildbeschreibung. Kostenlos über Cloudflare Workers AI; optional über die Claude-API.
"""
import hashlib
import json
import os
import random
import re
import time

import requests

from .einstellungen import EIGENE_TEXTE, KitFehler
from .sprache import INHALT, INHALT_DE, WIKI, ausgabesprache_regel, falsche_sprache, nicht_englisch, p, t

WIKI_API = "https://{lang}.wikipedia.org/w/api.php"
def _cf_oder_pollinations(nachrichten, modell):
    if os.environ.get("KIT_TEXT_KI") == "pollinations":
        return _pollinations_chat(nachrichten)
    return _cloudflare_chat(nachrichten, modell)


def textmodelle():
    """Reihenfolge der kostenlosen Text-Modelle. einstellungen.yml → ki_textmodell stellt eines nach vorn."""
    wunsch = os.environ.get("KIT_TEXT_MODELL", "").strip()
    return ([wunsch] if wunsch else []) + [m for m in CF_TEXT_MODELLE if m != wunsch]


CF_TEXT_MODELLE = [
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/zai-org/glm-4.7-flash",
    "@cf/google/gemma-4-26b-a4b-it",
]
CLAUDE_MODELL = "claude-haiku-5-5"
MAX_ZEICHEN = 9000
MIN_ZEICHEN = 1500
MAX_ARTIKEL_PRO_LAUF = 6

HTTP = requests.Session()
HTTP.headers["User-Agent"] = "Insta-Autopilot/2.0 (Story-Reels aus Wikipedia)"


# ---------------------------------------------------------------- Wikipedia

def _sprache(schluessel):
    """'en:Mary Celeste' -> ('en', 'Mary Celeste'); ohne Präfix die Sprache des Kits."""
    lang, sep, titel = schluessel.partition(":")
    return (lang, titel) if sep and lang in ("de", "en", WIKI) else (WIKI, schluessel)


def _praefix(lang):
    return "" if lang == WIKI else f"{lang}:"


def _wiki(params, lang, http=HTTP):
    params = {"format": "json", "formatversion": 2, **params}
    for versuch in range(4):
        resp = http.get(WIKI_API.format(lang=lang), params=params, timeout=30)
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(5 * (versuch + 1))
            continue
        resp.raise_for_status()
        return resp.json()
    raise KitFehler(t("Wikipedia ist gerade nicht erreichbar. Beim nächsten Lauf wird es erneut versucht.",
                      "Wikipedia is not reachable right now. The next run tries again."))


def suchen(begriff, lang=WIKI, http=HTTP, zufall=random, beste=False):
    """Suchtreffer. beste=True: die besten Treffer zuerst (für einen gesuchten Titel), sonst eine zufällige
    Seite der Trefferliste (für Abwechslung bei Suchbegriffen)."""
    daten = _wiki({"action": "query", "list": "search", "srsearch": begriff, "srnamespace": 0,
                   "sroffset": 0 if beste else zufall.choice([0, 0, 20, 40]), "srlimit": 20}, lang, http)
    praefix = _praefix(lang)
    return [praefix + x["title"] for x in daten.get("query", {}).get("search", [])]


def artikel(schluessel, http=HTTP):
    """(Schlüssel, Titel, Text, URL, Schlüssel in anderen Sprachen) oder None."""
    lang, titel = _sprache(schluessel)
    daten = _wiki({"action": "query", "prop": "extracts|pageprops|info|langlinks", "explaintext": 1,
                   "redirects": 1, "titles": titel, "inprop": "url", "ppprop": "disambiguation",
                   "lllimit": 50}, lang, http)
    seiten = daten.get("query", {}).get("pages", [])
    if not seiten or seiten[0].get("missing") or "disambiguation" in seiten[0].get("pageprops", {}):
        return None
    seite = seiten[0]
    text = re.sub(r"\n{3,}", "\n\n", seite.get("extract", "")).strip()
    text = re.split(r"\n== (Literatur|Weblinks|Einzelnachweise|Rezeption|References|External links|"
                    r"Further reading|See also|In popular culture|Notes)", text)[0]
    praefix = _praefix(lang)
    andere = {_praefix(ll["lang"]) + ll["title"]
              for ll in seite.get("langlinks", []) if ll.get("lang") in ("de", "en")}
    return praefix + seite["title"], seite["title"], text[:MAX_ZEICHEN], seite.get("fullurl", ""), andere


def kandidaten(g, benutzt, http=HTTP, zufall=random, vorschlaege=None):
    """Erst die Startartikel, dann die Artikel-Vorschläge der KI, dann über die Suchbegriffe."""
    for s in g["startartikel"]:
        if s not in benutzt:
            yield s
    for titel in (vorschlaege() if vorschlaege else []):
        if titel not in benutzt:
            yield titel
    suchen_liste = [(b, WIKI) for b in g["suchbegriffe"]] + [(b, "en") for b in g["suchbegriffe_englisch"]]
    for _ in range(8):
        if not suchen_liste:
            return
        begriff, lang = zufall.choice(suchen_liste)
        for s in suchen(begriff, lang, http, zufall):
            titel = _sprache(s)[1]
            if s not in benutzt and not titel.startswith(("Liste ", "List of ")) and "Begriffsklärung" not in titel \
                    and "(disambiguation)" not in titel:
                yield s


# ---------------------------------------------------------------- Text-KI

KOPF = """Du schreibst Skripte für kurze Instagram-Reels auf Deutsch. Ein Sprecher
liest den Text vor, der Text steht auch im Bild. Zu jeder Szene wird ein KI-Bild erzeugt.

{beschreibung}Thema des Accounts: {thema}

Der Auftrag des Nutzers ist verbindlich: Inhalt, Ton, Zielgruppe, Erzählweise, Perspektive und alles, was er
ausschließt, gelten für jedes Skript. Die Regeln unten regeln nur Form und Sicherheit. Beispiele darin zeigen nur
die Form, nie das Thema. Widerspricht eine inhaltliche Regel dem Auftrag, gilt der Auftrag."""

QUELLEN_REGELN = {
    "eigene_quelle": """
Mach aus dem mitgelieferten Abschnitt (aus den eigenen Unterlagen des Nutzers) ein Reel: je nachdem, was der Text
hergibt, eine kurze Geschichte oder Wissen mit den spannendsten Punkten. WICHTIGSTE REGEL: Nur Inhalte aus diesem
Text, nichts dazuerfinden. Einfache Sprache, keine Fachbegriffe ohne Erklärung. Gib dem Reel einen kurzen "titel".
Antworte nur dann mit "geeignet": false, wenn der Abschnitt fast keinen verwertbaren Inhalt hat
(z.B. Inhaltsverzeichnis, Impressum).
""",
    "wissen_text": """
Das Reel vermittelt Wissen. WICHTIGSTE REGEL: Alle Fakten, Zahlen und Namen stammen aus dem mitgelieferten
Artikel (Wikipedia oder Reiseführer Wikivoyage). Nichts dazuerfinden. Erkläre für Laien: keine Fachbegriffe
ohne Erklärung, lieber einfache, anschauliche Worte. Wähle aus dem Artikel genau die Fakten, die zum Auftrag des
Nutzers passen. Antworte mit "geeignet": false, wenn der Artikel fast keine Fakten enthält oder nicht zum Auftrag des
Nutzers passt. Formuliere nie einen Irrtum als Tatsache. Gib dem Reel einen kurzen "titel".
""",
    "wissen": """
Das Reel vermittelt nützliches Wissen zum Thema des Nutzers: Tipps, eine kurze Anleitung oder überraschende
Fakten. Formuliere nur, was stimmt: nie einen Irrtum oder eine Vermutung als Tatsache. Nur korrekte, allgemein anerkannte Informationen. Erfinde keine Studien,
Zahlen oder Zitate. Keine Heilversprechen, keine Finanz- oder Rechtsberatung, nichts Gefährliches.
Konkret statt allgemein: lieber eine bestimmte Handlung oder ein bestimmtes Detail als eine Floskel.
Gib dem Reel einen kurzen "titel".
""",
    "nacherzaehlung": """
Erzähle eine bekannte, überlieferte Geschichte nach, aus der Überlieferung, die der Auftrag des Nutzers nennt. Bleib nah an der überlieferten Fassung: gleiche Figuren, gleiche Handlung, gleiches
Ende. Erfinde nichts Wesentliches dazu. Erzähle in heutigem, lebendigem Deutsch, respektvoll gegenüber
Glauben und Kultur. Bist du dir bei der Handlung nicht sicher, antworte mit "geeignet": false.
Gib der Geschichte einen kurzen "titel".
""",
    "nacherzaehlung_text": """
Erzähle die Geschichte aus dem mitgelieferten Text nach (Originaltext oder Inhaltsangabe). WICHTIGSTE REGEL:
Nur Inhalte aus diesem Text, nichts dazuerfinden. Namen, Orte und Ablauf genau wie im Text. Erzähle in heutigem, lebendigem Deutsch (nicht in altertümlicher Sprache),
respektvoll. Eine kurze, bekannte Formulierung aus dem Original darf als wörtliches Zitat vorkommen.
Gib der Geschichte einen kurzen "titel".
""",
    "wikipedia": """
WICHTIGSTE REGEL: Verwende AUSSCHLIESSLICH Fakten aus dem Wikipedia-Artikel. Erfinde keine Namen,
Zahlen, Daten, Zitate oder Details. Ist etwas ungeklärt oder umstritten, sag das klar.

Lehne den Artikel ab ("geeignet": false), wenn er nicht zum Thema passt, zu wenig Stoff für {szenen} Szenen
hat, Kinder Opfer von Gewalt sind, sexuelle Gewalt im Mittelpunkt steht, es um lebende Privatpersonen
nach 2010 geht oder er Hass, Terror oder menschenverachtende Verschwörungsmythen fördern könnte.
""",
    "eigene_texte": """
WICHTIGSTE REGEL: Verwende AUSSCHLIESSLICH die Inhalte aus dem Text des Nutzers. Erfinde keine Namen,
Zahlen, Daten, Zitate oder Details dazu. Ist der Text kurz, bleib nah am Text.

Lehne den Text nur ab ("geeignet": false), wenn er Hass, Gewaltverherrlichung oder sexuelle Inhalte
enthält oder echte Privatpersonen bloßstellt.
""",
    "fiktion": """
Erfinde eine NEUE, frei erfundene Geschichte, die genau zum Thema und zur Beschreibung des Accounts passt
(Ort, Zeit, Stimmung). Sie darf nicht wie ein echtes Ereignis wirken: keine echten Personen, keine echten
Firmen, keine echten Verbrechen, keine konkreten echten Daten. Erfundene Orte und Namen sind erlaubt.
So wird sie gut: EIN konkreter Ort mit Namen, EINE Hauptfigur (oder "du"), sinnliche Details (Geräusche,
Gerüche, Licht), jede Szene steigert die Spannung, die letzte Szene bringt eine überraschende Wendung.
Keine allgemeinen Sätze wie "In alten Zeiten …" oder "Bis heute weiß niemand …". Spannend ja, aber ohne Splatter, ohne
Gewalt an Kindern, ohne sexuelle Inhalte. Gib der Geschichte zusätzlich einen kurzen "titel".
""",
}

FORMAT = """
Antworte NUR mit JSON in genau diesem Format:
{"geeignet": true, "grund": "kurz", "titel": "...",
 "hook": {"text": "...", "bild": "..."},
 "szenen": [{"text": "...", "bild": "..."}, ... genau {szenen} Szenen ...],
 "frage": "...",
 "hashtags": ["#...", "#..."]}

"""

REGELN = """Regeln:
- hook.text: 1 packender, ganzer Satz mit 6 bis 14 Wörtern, aus DERSELBEN Geschichte (gleicher Ort, gleiche
  Figur). Am besten ein Detail aus der Wendung, das neugierig macht, ohne sie zu verraten.
- {szenen} Szenen mit je 12 bis 18 Wörtern, jede Szene ein ganzer, bildhafter Satz. {bogen}
  Kein Fülltext. Nur einfache, natürliche deutsche Wörter, die man so auch sagen würde.
  Schreib so, dass es ein 12-Jähriger versteht (außer der Auftrag nennt eine andere Zielgruppe): Fachbegriffe
  höchstens einer pro Szene und nur, wenn er im selben Satz einfach erklärt wird.
  Der Hook ist ein Staun- oder Neugier-Satz für alle, kein Fachsatz.
- "frage": kurze Frage an die Zuschauer, höchstens 8 Wörter, endet mit "?". Sie bezieht sich auf etwas,
  das in den Szenen wirklich vorkommt, und die Zuschauer beantworten sie mit Meinung, Erfahrung oder Vermutung,
  nie eine Frage, deren Antwort schon im Video steht. Alles, was Hook und Frage ankündigen (z.B. ein Geheimnis,
  eine Entdeckung), muss in der Geschichte auch auftauchen. Szene 1 wiederholt den Hook nicht.
- Kurze Sätze zum Vorlesen, Zahlen als Ziffern, keine Emojis. Jeder Satz endet mit . ? oder !
- Pro Szene genau 1 Schlüsselwort in *Sternchen* (wird farbig hervorgehoben): das wichtigste
  Substantiv oder die Überraschung, kein Adjektiv wie "dunkel" oder "kalt".
- Respektvoll, keine blutigen Details.
- "bild": Bildbeschreibung AUF ENGLISCH, 10 bis 25 Wörter: Ort, Stimmung, Licht, Gegenstände.
  Keine erkennbaren realen Personen (lieber Silhouetten), kein Text im Bild, kein Blut.
  Nie den Namen einer realen Person in "bild" schreiben, sondern die Rolle ("a 1940s US Navy pilot").
  Spielt die Geschichte in der Vergangenheit, nennt jedes "bild" die Zeit und zeitgemäße Dinge (z.B. "1945,
  WWII-era propeller torpedo bombers", "18th-century sailing ship"), damit keine modernen Fahrzeuge, Gebäude
  oder Kleider im Bild landen.
  Tiere immer ganz und in natürlicher Haltung zeigen, nie als Nahaufnahme von Maul, Zähnen, Augen oder
  anderen Körperteilen (daraus macht die Bild-KI Monster).
- "hashtags": 2 bis 3 passende deutsche Hashtags."""


BOGEN = {
    "wissen": ("Aufbau: jede Szene EIN Tipp, Schritt oder Fakt, in sinnvoller Reihenfolge. Die letzte Szene "
               "fasst zusammen oder bringt den wichtigsten Tipp. Der Hook macht neugierig (überraschende "
               "Aussage oder Frage). Die Frage lädt zum Mitmachen ein: bei Tipps z.B. welchen man zuerst ausprobiert, bei Fakten "
               "eine Staun- oder Meinungsfrage, die zum Inhalt passt."),
    "nacherzaehlung": ("Bogen wie im Original: Ausgangslage, Wendepunkt, Höhepunkt, Ende. Die letzte Szene "
                       "bringt das Ende oder die Lehre der Geschichte."),
    "geschichte": ("Bogen: Ort und Zeit, Ereignis, überraschendes Detail, Erklärungen oder Theorien, Auflösung "
                   "oder offenes Ende. Die LETZTE Szene ist die Wendung: etwas Unerwartetes, das alles davor "
                   "in neuem Licht zeigt."),
}


# ---- Englische Fassungen der KI-Anweisungen (gleicher Inhalt wie die deutschen) ----
KOPF_EN = """You write scripts for short Instagram Reels in English. A narrator
reads the text aloud, and the text is also shown on screen. An AI image is generated for every scene.

{beschreibung}Topic of the account: {thema}

The user's brief is binding: content, tone, audience, storytelling style, point of view and everything the user
excludes apply to every script. The rules below only cover format and safety. Their examples only show the format,
never the topic. If a content rule contradicts the brief, the brief wins."""

QUELLEN_REGELN_EN = {
    "eigene_quelle": """
Turn the supplied section (from the user's own documents) into a Reel: depending on what the text offers, a short
story or knowledge with the most interesting points. MOST IMPORTANT RULE: only content from this text, invent
nothing. Plain language, no jargon without explanation. Give the Reel a short "titel".
Answer with "geeignet": false only if the section has almost no usable content (e.g. a table of contents or
an imprint).
""",
    "wissen_text": """
The Reel teaches something. MOST IMPORTANT RULE: all facts, numbers and names come from the supplied article
(Wikipedia or the travel guide Wikivoyage). Invent nothing. Explain it for a general audience: no jargon
without explanation, use simple, vivid words instead. Pick exactly the facts from the article that fit the user's
brief. Answer with "geeignet": false if the article contains almost no facts or does not fit the user's brief.
Never state a misconception as fact. Give the Reel a short "titel".
""",
    "wissen": """
The Reel shares useful knowledge on the user's topic: tips, a short how-to or surprising facts. Only state what
is true: never present a misconception or a guess as fact. Only correct, widely accepted information. Do not
invent studies, numbers or quotes. No health promises, no financial or legal advice, nothing dangerous.
Concrete rather than generic: a specific action or detail beats a platitude. Give the Reel a short "titel".
""",
    "nacherzaehlung": """
Retell a well-known traditional story from the tradition the user's brief names. Stay close to
the traditional version: same characters, same plot, same ending. Do not invent anything essential. Tell it in
modern, lively English, respectful of faith and culture. If you are not sure about the plot, answer with
"geeignet": false. Give the story a short "titel".
""",
    "nacherzaehlung_text": """
Retell the story from the supplied text (original text or plot summary). MOST IMPORTANT RULE: only content from
this text, invent nothing. Names, places and sequence exactly as in the text. Tell it in modern, lively English
(not archaic language), respectfully. A short, famous phrase from the original may appear as a direct quote.
Give the story a short "titel".
""",
    "wikipedia": """
MOST IMPORTANT RULE: use ONLY facts from the Wikipedia article. Do not invent names, numbers, dates, quotes
or details. If something is unresolved or disputed, say so clearly.

Reject the article ("geeignet": false) if it does not fit the topic, has too little material for {szenen}
scenes, children are victims of violence, sexual violence is central, it is about living private individuals
after 2010, or it could promote hatred, terror or dehumanising conspiracy myths.
""",
    "eigene_texte": """
MOST IMPORTANT RULE: use ONLY the content of the user's text. Do not add names, numbers, dates, quotes or
details. If the text is short, stay close to it.

Reject the text ("geeignet": false) only if it contains hatred, glorified violence or sexual content, or
exposes real private individuals.
""",
    "fiktion": """
Invent a NEW, completely fictional story that fits the account's topic and description exactly (place, time,
mood). It must not look like a real event: no real people, no real companies, no real crimes, no specific real
dates. Invented places and names are allowed.
What makes it good: ONE concrete named place, ONE main character (or "you"), sensory details (sounds, smells,
light), every scene raises the tension, and the last scene brings a surprising twist.
No generic sentences like "In ancient times …" or "To this day nobody knows …". Thrilling yes, but no
gore, no violence against children, no sexual content. Also give the story a short "titel".
""",
}

REGELN_EN = """Rules:
- hook.text: 1 gripping, complete sentence with 6 to 14 words, from the SAME story (same place, same
  character). Ideally a detail from the twist that makes people curious without giving it away.
- {szenen} scenes with 12 to 18 words each, every scene one complete, vivid sentence. {bogen}
  No filler. Only simple, natural English words that people would actually say.
  Write so a 12-year-old understands it (unless the brief names another audience): technical terms at most one
  per scene, and only if it is explained simply in the same sentence.
  The hook is a sentence of wonder or curiosity for everyone, not a technical statement.
- "frage": a short question to the viewers, at most 8 words, ending with "?". It refers to something that
  really happens in the scenes, and viewers answer it with their opinion, experience or guess, never a question
  whose answer is already in the video. Everything the hook and the question promise (e.g. a secret, a discovery)
  must actually appear in the story. Scene 1 does not repeat the hook.
- Short sentences for reading aloud, numbers as digits, no emojis. Every sentence ends with . ? or !
- Exactly 1 keyword per scene in *asterisks* (it gets highlighted in colour): the most important noun or the
  surprise, not an adjective like "dark" or "cold".
- Respectful, no gory details.
- "bild": image description IN ENGLISH, 10 to 25 words: place, mood, light, objects.
  No recognisable real people (prefer silhouettes), no text in the image, no blood.
  Never write a real person's name in "bild": describe the role instead ("a 1940s US Navy pilot").
  If the story is set in the past, every "bild" names the period and period-correct things (e.g. "1945,
  WWII-era propeller torpedo bombers", "18th-century sailing ship"), so that no modern vehicles, buildings or
  clothes appear.
  Always show animals whole and in a natural pose, never as a close-up of a mouth, teeth, eyes or other body
  parts (the image AI turns those into monsters).
- "hashtags": 2 to 3 fitting English hashtags.
- Keep the JSON keys exactly as shown (they are German), but write all values in English."""

BOGEN_EN = {
    "wissen": ("Structure: each scene ONE tip, step or fact, in a sensible order. The last scene sums up or "
               "delivers the most important tip. The hook makes people curious (a surprising statement or "
               "question). The question invites people to join in: for tips e.g. which one they will try first, "
               "for facts a question of wonder or opinion that fits the content."),
    "nacherzaehlung": ("Arc as in the original: situation, turning point, climax, ending. The last scene brings "
                       "the ending or the lesson of the story."),
    "geschichte": ("Arc: place and time, event, surprising detail, explanations or theories, resolution or open "
                   "ending. The LAST scene is the twist: something unexpected that puts everything before it in "
                   "a new light."),
}

FAKTENCHECK_EN = """You check a Reel script against its source text (hook = 0, scenes from 1).
Report ONLY real content errors: a number, a name, a place, a time, an event or a cause that is different in the
source text or completely made up, or a claim that the source text explicitly calls false.
Check every number and date: does it belong to THIS event in the source (e.g. departure vs. arrival, start vs. end,
minutes vs. hours)? Also report a scene that contradicts another scene or itself.
NOT errors: simplifications, casual wording, punchy phrasing for social media, missing qualifiers like
"according to researchers" or "about", questions, tips and general knowledge.
When in doubt, do NOT report it.
Answer ONLY with JSON: {"falsch": [numbers], "gruende": ["short reason per number"]}"""

IDEEN_EN = {
    "wikipedia": ('Name {n} specific titles of ENGLISH Wikipedia articles (exactly as the article title) that make '
                  'a gripping short, true story and fit the user\'s brief exactly. Only single events, places, cases, '
                  'people, discoveries or stories, no broad topics and no lists, no living private individuals. '
                  'JSON: {{"ideen": [{{"titel": "..."}}]}}'),
    "nacherzaehlung": ('Name {n} well-known traditional stories (legends, myths, tales, parables, fables, folklore …) '
                       'from exactly the tradition, culture or collection the user\'s brief asks for. In "stelle" put '
                       'the exact origin or reference (collection, author, chapter or source passage). As "titel" use '
                       'the usual English title.{bibel} JSON: {{"ideen": [{{"titel": "...", "stelle": "..."}}]}}'),
    "wissen": ('Name {n} specific topics for one short knowledge Reel each that fit the user\'s brief exactly: tips, '
               'small how-tos or surprising facts, whatever the brief asks for. Each topic is ONE concrete thing, not '
               'a broad field. No formats like "myths" or "myth vs. truth", no questions to the user about their own '
               'photos or things. For factual knowledge put the title of the ENGLISH Wikipedia article that contains '
               'exactly these facts in "wikipedia" (the article must be about this very thing). For a travel destination '
               'put the place or region in "reiseziel". Otherwise leave both empty. '
               'JSON: {{"ideen": [{{"titel": "...", "wikipedia": "article title or empty", '
               '"reiseziel": "place or empty"}}]}}'),
}


def system_prompt(thema, quelle="wikipedia", szenen=6, beschreibung=""):
    zusatz = p(f'AUFTRAG DES NUTZERS (das Wichtigste):\n"""{beschreibung}"""\n\n',
               f'THE USER\'S BRIEF (the most important part):\n"""{beschreibung}"""\n\n') if beschreibung else ""
    b = BOGEN if INHALT_DE else BOGEN_EN
    bogen = b["wissen"] if quelle.startswith("wissen") else (
        b["nacherzaehlung"] if quelle.startswith("nacherzaehlung") else b["geschichte"])
    regeln = QUELLEN_REGELN if INHALT_DE else QUELLEN_REGELN_EN
    kopf = p(KOPF, KOPF_EN).format(thema=thema, beschreibung=zusatz)
    text = kopf + p(regeln[quelle], regeln[quelle]) + FORMAT + p(REGELN, REGELN_EN) + ausgabesprache_regel()
    return text.replace("{szenen}", str(szenen)).replace("{bogen}", p(bogen, bogen))


def _anfuehrungszeichen_reparieren(text):
    """Setzt unmaskierte " innerhalb von Texten in JSON zu \" um (häufiger KI-Fehler)."""
    aus, im_text, i = [], False, 0
    while i < len(text):
        c = text[i]
        if c == "\\" and im_text:
            aus.append(text[i:i + 2])
            i += 2
            continue
        if c == '"':
            if not im_text:
                im_text = True
            else:
                rest = text[i + 1:].lstrip()
                if not rest or rest[0] in ",:}]":
                    im_text = False
                else:
                    aus.append('\\"')
                    i += 1
                    continue
        aus.append(c)
        i += 1
    return "".join(aus)


def _json_aus(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("keine JSON-Antwort")
    roh = text[a:b + 1]
    try:
        return json.loads(roh)
    except json.JSONDecodeError:
        repariert = re.sub(r",\s*([}\]])", r"\1", _anfuehrungszeichen_reparieren(roh))
        return json.loads(repariert)


def _woerter(text):
    return len(re.sub(r"[*]", "", text).split())


def englisch(text):
    """True, wenn ein Satz in der falschen Sprache geschrieben ist (nicht in der Inhaltssprache)."""
    return falsche_sprache(text)


def _wiederholt(saetze):
    """Dasselbe hervorgehobene Schlüsselwort (*…*) in der Hälfte der Sätze (mind. 3): Zeichen für ein Skript, das auf der
    Stelle tritt ("il *sangue* di San Gennaro" in jedem Satz)."""
    zaehler = {}
    for satz in saetze:
        for w in set(m.strip().lower() for m in re.findall(r"\*([^*]+)\*", str(satz or ""))):
            zaehler[w] = zaehler.get(w, 0) + 1
    wort, n = max(zaehler.items(), key=lambda x: x[1], default=(None, 0))
    return wort if n >= max(3, (len([x for x in saetze if x]) + 1) // 2) else None


def pruefen(skript, soll=6):
    """Liste von Problemen; leer = in Ordnung. Die Meldungen gehen als Korrekturwunsch an die KI zurück."""
    probleme = []
    teile = [(skript.get("hook") or {}).get("text", "")] + [s.get("text", "") for s in skript.get("szenen") or []
                                                           if isinstance(s, dict)] + [skript.get("frage", "")]
    if any(englisch(x) for x in teile):
        probleme.append(p("Teile sind auf Englisch. Schreibe ALLES auf Deutsch, jeden Satz, auch wenn die Quelle "
                   "englisch ist oder du auf Englisch nachdenkst",
                   "Parts are not in English. Write EVERYTHING in English, every sentence, even if the source "
                   "is in another language"))
    wdh = _wiederholt(teile[:-1])
    if wdh:
        probleme.append(p(f"\"{wdh}\" kommt in fast jedem Satz vor. Sag es einmal und erzähl dann weiter: "
                          "jede Szene bringt eine neue Information, ein neues Detail oder eine Wendung",
                          f"\"{wdh}\" appears in almost every sentence. Say it once and move the story on: "
                          "every scene adds a new fact, detail or twist"))
    hook = skript.get("hook") or {}
    if not hook.get("text") or not hook.get("bild"):
        probleme.append(p("hook braucht text und bild", "hook needs text and bild"))
    elif _woerter(hook["text"]) > 16:
        probleme.append(p("hook ist zu lang (max. 14 Wörter)", "hook is too long (max. 14 words)"))
    elif re.search(r"[.!?]\s+\*?[\wÄÖÜäöüß'-]+\*?[.!?]?$", hook["text"]):
        probleme.append(p("hook: am Ende hängt ein einzelnes Wort, bitte nur der Satz",
                   "hook: a single word is dangling at the end, only the sentence please"))
    elif _woerter(hook["text"]) < 5:
        probleme.append(p("hook ist zu kurz: ein ganzer, neugierig machender Satz mit 6 bis 14 Wörtern",
                   "hook is too short: one complete, intriguing sentence with 6 to 14 words"))
    szenen = skript.get("szenen") or []
    if not max(3, soll - 1) <= len(szenen) <= soll + 2:
        probleme.append(p(f"es müssen {soll} Szenen sein, nicht {len(szenen)}",
                   f"there must be {soll} scenes, not {len(szenen)}"))
    for i, s in enumerate(szenen, 1):
        if not isinstance(s, dict) or not s.get("text") or not s.get("bild"):
            probleme.append(p(f"Szene {i} braucht text und bild", f"scene {i} needs text and bild"))
        elif not 9 <= _woerter(s["text"]) <= 24:
            probleme.append(p(f"Szene {i} hat {_woerter(s['text'])} Wörter, nötig sind 12 bis 18",
                       f"scene {i} has {_woerter(s['text'])} words, 12 to 18 are needed"))
        elif re.search(r"[.!?]\s+\*?[\wÄÖÜäöüß'-]+\*?[.!?]?$", s["text"]):
            probleme.append(p(f"Szene {i}: am Ende hängt ein einzelnes Wort. Das Schlüsselwort im Satz mit *Sternchen* "
                       "markieren, nicht extra anhängen",
                       f"scene {i}: a single word is dangling at the end. Mark the keyword inside the sentence "
                       "with *asterisks*, do not append it"))
    if szenen and isinstance(szenen[0], dict) and _aehnlich(hook.get("text", ""), szenen[0].get("text", "")):
        probleme.append(p("Szene 1 wiederholt den Hook. Führe die Geschichte stattdessen weiter",
                          "Scene 1 repeats the hook. Take the story further instead"))
    frage = str(skript.get("frage", ""))
    if not frage.endswith("?") or _woerter(frage) > 10:
        probleme.append(p("frage muss kurz sein und mit ? enden", "frage must be short and end with ?"))
    elif _woerter(frage) < 3 or _halbe_frage(frage):
        probleme.append(p("frage ist unvollständig: ein ganzer Fragesatz mit 4 bis 10 Wörtern, den man ohne "
                          "Vorwissen beantworten kann",
                          "frage is incomplete: a full question with 4 to 10 words that anyone can answer"))
    return probleme


# Präpositionen und Bindewörter, mit denen eine Frage nicht enden kann ("¿Fracasó por?")
HALBE_ENDE = {"por", "para", "de", "del", "con", "sin", "en", "a", "que", "y", "o", "porque", "for", "by", "of", "to",
              "with", "because", "and", "or", "the", "a", "an", "wegen", "durch", "für", "mit", "von", "weil", "und",
              "oder", "der", "die", "das", "pour", "par", "avec", "parce", "et", "ou", "le", "la", "les", "per", "di",
              "da", "con", "perché", "e", "il", "voor", "door", "met", "omdat", "en", "of", "het", "przez", "dla",
              "bo", "i", "z", "için", "ile", "ve", "veya", "porquê", "com", "pelo", "pela", "um", "uma"}


def _halbe_frage(frage):
    woerter = re.findall(r"[^\W\d_]+", str(frage).lower())
    return bool(woerter) and woerter[-1] in HALBE_ENDE


def _aehnlich(a, b):
    """True, wenn der zweite Satz fast nur aus den Wörtern des ersten besteht (Wiederholung)."""
    wa = set(re.findall(r"[^\W\d_]{3,}|\d+", str(a).replace("*", "").lower()))
    wb = set(re.findall(r"[^\W\d_]{3,}|\d+", str(b).replace("*", "").lower()))
    return len(wa) >= 3 and len(wa & wb) >= 0.7 * len(wa)


PERSON_WORT = re.compile(r"\b(portrait|face|man|woman|men|women|boy|girl|pilot|captain|general|king|queen|"
                         r"soldier|officer|lieutenant|sailor|he|she|his|her|wearing|uniform|person)\b", re.I)


def _personenname(bild, text):
    """Name einer realen Person aus der Geschichte, der in der Bildbeschreibung steht ("Charles C. Taylor").
    KI-Bilder machen daraus ein erfundenes Gesicht, das als echtes Porträt durchgeht."""
    bild = str(bild or "")
    if not PERSON_WORT.search(bild):
        return None
    for m in re.finditer(r"\b[A-ZÀ-Ý][\w'-]+(?:\s+(?:[A-Z]\.|[A-ZÀ-Ý][\w'-]+)){1,3}", bild):
        name = m.group(0)
        teile = [w for w in name.split() if len(w) > 2]
        if len(teile) >= 2 and teile[-1] in text and teile[0] in text:
            return name
    return None


def bild_probleme(skript):
    """Bildbeschreibungen auf Deutsch oder mit Schrift/Symbolen (KI-Bilder können keine Schrift).
    Nur ein Korrekturwunsch: was danach bleibt, fängt die Bildprüfung ab."""
    probleme = []
    bilder = [("hook", (skript.get("hook") or {}).get("bild", ""))] + [
        (f"{p('Szene', 'scene')} {i}", s.get("bild", "")) for i, s in enumerate(skript.get("szenen") or [], 1)
        if isinstance(s, dict)]
    gesamt = " ".join([str((skript.get("hook") or {}).get("text", ""))] + [
        str(x.get("text", "")) for x in skript.get("szenen") or [] if isinstance(x, dict)])
    for wo, bild in bilder:
        name = _personenname(bild, gesamt)
        if name:
            probleme.append(p(f"\"bild\" von {wo} nennt die reale Person \"{name}\". Beschreibe stattdessen ihre "
                              "Rolle und Zeit (z.B. \"a 1940s US Navy pilot\"), ohne Namen",
                              f"\"bild\" of {wo} names the real person \"{name}\". Describe their role and period "
                              "instead (e.g. \"a 1940s US Navy pilot\"), without the name"))
            continue
        if bild and (falsche_sprache(bild, "en") or nicht_englisch(bild)):
            probleme.append(p(f"\"bild\" von {wo} ist nicht auf Englisch. Bildbeschreibungen IMMER auf Englisch",
                              f"\"bild\" of {wo} is not in English. Image descriptions ALWAYS in English"))
        elif BILD_NAHAUFNAHME.search(str(bild)):
            probleme.append(p(f"\"bild\" von {wo} ist eine Nahaufnahme eines Körperteils "
                              f"({BILD_NAHAUFNAHME.search(str(bild)).group(0)}). Zeige das Tier oder die Person ganz, "
                              "in natürlicher Haltung",
                              f"\"bild\" of {wo} is a close-up of a body part "
                              f"({BILD_NAHAUFNAHME.search(str(bild)).group(0)}). Show the whole animal or person "
                              "in a natural pose"))
        elif BILD_SCHRIFT.search(str(bild)):
            probleme.append(p(f"\"bild\" von {wo} zeigt etwas mit Schrift oder Symbolen "
                              f"({BILD_SCHRIFT.search(str(bild)).group(0)}). Beschreibe stattdessen eine konkrete "
                              "Szene ohne Schilder, Plakate, Bücher, Karten, Bildschirme oder Symbole",
                              f"\"bild\" of {wo} shows something with writing or symbols "
                              f"({BILD_SCHRIFT.search(str(bild)).group(0)}). Describe a concrete scene instead, without "
                              "signs, posters, books, maps, screens or symbols"))
    return probleme


# Nahaufnahmen von Maul, Zähnen, Augen … werden bei KI-Bildern oft zu Monstern ("dolphin's mouth" → Hai-Rachen)
BILD_NAHAUFNAHME = re.compile(r"\b(close-?ups?|macro|extreme detail)\b[^.,;]{0,40}?\b(mouth|teeth|tooth|jaws?|"
                              r"eyes?|beak|snout|tongue|claws?|paws?|hands?|fins?|skin|nose)\b|"
                              r"\b(open mouth|bared teeth|wide jaws)\b", re.I)


# KI-Bilder können keine Schrift: Motive mit Schrift oder Symbolen werden zu Kauderwelsch
BILD_SCHRIFT = re.compile(r"\b(signs?|signposts?|placards?|posters?|banners?|billboards?|books?|newspapers?|"
                          r"letters?|scrolls?|maps?|plaques?|labels?|logos?|symbols?|icons?|text|writing|written|"
                          r"inscriptions?|screens?|monitors?|documents?|charts?|diagrams?|infographics?|"
                          r"Schild(er)?|Plakate?n?|Zeitung(en)?|Symbol(e)?|Logo)\b", re.I)


def nur_ein_schluesselwort(t):
    """Lässt nur das erste *Wort* hervorgehoben, weitere Sternchen fallen weg."""
    teile = re.split(r"(\*[^*]+\*)", t)
    gesehen = False
    for i, teil in enumerate(teile):
        if teil.startswith("*") and teil.endswith("*") and len(teil) > 2:
            if gesehen:
                teile[i] = teil[1:-1]
            gesehen = True
    return "".join(teile)


def aufraeumen(skript):
    def satz(t):
        t = nur_ein_schluesselwort(re.sub(r"\s+", " ", str(t)).strip())
        return t if not t or t[-1] in ".?!" else t + "."
    skript["hook"]["text"] = satz(skript["hook"]["text"])
    for s in skript["szenen"]:
        s["text"] = satz(s["text"])
        s["bild"] = re.sub(r"[*]", "", str(s["bild"])).strip()
    skript["hook"]["bild"] = re.sub(r"[*]", "", str(skript["hook"]["bild"])).strip()
    tags = []
    for tag in skript.get("hashtags") or []:
        tag = "#" + re.sub(r"[^\wäöüß]", "", str(tag).lower())
        if len(tag) > 2 and tag not in tags:
            tags.append(tag)
    skript["hashtags"] = tags[:3]
    return skript


def _denkt(modell):
    """Modelle, die vor der Antwort "nachdenken": brauchen mehr Platz, sonst fehlt am Ende das JSON."""
    return any(x in modell for x in ("gpt-oss", "glm-", "gemma-4", "qwq", "deepseek-r1"))


def _cloudflare_chat(nachrichten, modell, http=HTTP):
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token:
        from .einstellungen import cloudflare_hinweis
        raise KitFehler(cloudflare_hinweis())
    resp = http.post(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}",
                     headers={"Authorization": f"Bearer {token}"}, timeout=180,
                     json={"messages": nachrichten, "max_tokens": 6000 if _denkt(modell) else 2500,
                           "temperature": 0.6})
    if resp.status_code in (401, 403) and "5035" not in resp.text:  # 5035 = Modell nur im Bezahl-Tarif
        raise KitFehler(t("Cloudflare lehnt den Zugang ab. Prüfe CLOUDFLARE_ACCOUNT_ID und ob der API-Token "
                          "die Berechtigung 'Workers AI' hat.",
                          "Cloudflare denies access. Check CLOUDFLARE_ACCOUNT_ID and that the API token has the "
                          "'Workers AI' permission."))
    if not resp.ok:
        from .einstellungen import KONTINGENT_HINWEIS, kontingent_leer
        if kontingent_leer(resp.text):
            if os.environ.get("POLLINATIONS_API_KEY", "").strip():
                print(t("  Cloudflare-Kontingent leer, nehme Pollinations",
                        "  Cloudflare allowance used up, using Pollinations"))
                return _pollinations_chat(nachrichten)
            raise KitFehler(KONTINGENT_HINWEIS)
        raise RuntimeError(f"{modell}: HTTP {resp.status_code} {resp.text[:200]}")
    ergebnis = resp.json().get("result", {})
    aus = ergebnis.get("response")
    if aus is None and ergebnis.get("choices"):
        aus = ergebnis["choices"][0]["message"]["content"]
    if aus is None and isinstance(ergebnis.get("output"), list):  # Antwortformat mancher neuer Modelle
        texte = [c.get("text", "") for o in ergebnis["output"] if o.get("type") == "message"
                 for c in o.get("content") or [] if isinstance(c, dict)]
        aus = "".join(texte) or None
    return json.dumps(aus, ensure_ascii=False) if isinstance(aus, (dict, list)) else (aus or "")


POLLINATIONS_MODELL = "openai"


def _pollinations_chat(nachrichten, modell=None, http=HTTP):
    """Optional: Text über pollinations.ai (OpenAI-kompatibel, Secret POLLINATIONS_API_KEY)."""
    schluessel = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    if not schluessel:
        raise KitFehler(t("Für Pollinations fehlt das Secret POLLINATIONS_API_KEY.",
                          "The secret POLLINATIONS_API_KEY is missing for Pollinations."))
    resp = http.post("https://gen.pollinations.ai/v1/chat/completions", timeout=180,
                     headers={"Authorization": f"Bearer {schluessel}"},
                     json={"model": os.environ.get("KIT_POLLINATIONS_MODELL") or POLLINATIONS_MODELL,
                           "messages": nachrichten, "temperature": 0.6,
                           "response_format": {"type": "json_object"}})
    if not resp.ok:
        raise RuntimeError(f"pollinations: HTTP {resp.status_code} {resp.text[:200]}")
    return resp.json()["choices"][0]["message"]["content"] or ""


def _claude_chat(nachrichten, http=HTTP):
    schluessel = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not schluessel:
        raise KitFehler(t("text_ki ist \"claude\", aber das Secret ANTHROPIC_API_KEY fehlt.",
                          "text_ai is \"claude\", but the secret ANTHROPIC_API_KEY is missing."))
    system = nachrichten[0]["content"]
    resp = http.post("https://api.anthropic.com/v1/messages", timeout=180,
                     headers={"x-api-key": schluessel, "anthropic-version": "2023-06-01"},
                     json={"model": CLAUDE_MODELL, "max_tokens": 2500, "system": system,
                           "messages": nachrichten[1:]})
    if resp.status_code in (401, 403):
        raise KitFehler(t("Die Claude-API lehnt den Schlüssel ab (ANTHROPIC_API_KEY prüfen).",
                          "The Claude API rejects the key (check ANTHROPIC_API_KEY)."))
    if not resp.ok:
        raise RuntimeError(f"Claude: HTTP {resp.status_code} {resp.text[:200]}")
    return "".join(b.get("text", "") for b in resp.json().get("content", []))


GEPRUEFTE_QUELLEN = ("wikipedia", "wissen_text", "nacherzaehlung_text", "eigene_quelle")

FAKTENCHECK = """Du prüfst ein Reel-Skript gegen seinen Quelltext (Hook = 0, Szenen ab 1).
Melde NUR echte inhaltliche Fehler: eine Zahl, ein Name, ein Ort, eine Zeitangabe, ein Ereignis oder eine
Ursache, die im Quelltext anders steht oder frei erfunden ist, oder eine Behauptung, die der Quelltext
ausdrücklich als falsch bezeichnet.
Prüfe jede Zahl und jedes Datum: gehört sie im Quelltext zu GENAU diesem Ereignis (z.B. Abfahrt oder Ankunft,
Beginn oder Ende, Minuten oder Stunden)? Melde auch eine Szene, die einer anderen Szene oder sich selbst widerspricht.
KEIN Fehler sind: Vereinfachungen, lockere Formulierungen, Zuspitzungen für Social Media, fehlende
Einschränkungen wie "nach Ansicht der Forscher" oder "etwa", Fragen, Tipps und allgemeines Weltwissen.
Im Zweifel NICHT melden.
Antworte NUR mit JSON: {"falsch": [Nummern], "gruende": ["kurz je Nummer"]}"""


def faktencheck(skript, quelltext, chat, modell):
    """Liste von Problemen (leer = alles durch die Quelle gedeckt)."""
    zeilen = [f"0: {skript['hook']['text']}"] + [f"{i}: {x['text']}" for i, x in enumerate(skript["szenen"], 1)]
    nachrichten = [{"role": "system", "content": FAKTENCHECK if INHALT_DE else FAKTENCHECK_EN},
                   {"role": "user", "content": p("Quelltext:\n", "Source text:\n") + quelltext[:9000]
                    + p("\n\nSkript:\n", "\n\nScript:\n") + "\n".join(zeilen)}]
    try:
        daten = _json_aus(chat(nachrichten, modell))
    except KitFehler:
        raise
    except Exception:  # noqa: BLE001 - Prüfung nicht möglich, dann gilt das Skript
        return []
    falsch = [n for n in daten.get("falsch") or [] if isinstance(n, int) and 0 <= n <= len(skript["szenen"])]
    gruende = [str(x) for x in daten.get("gruende") or []]
    # "Szene N:" bleibt in beiden Sprachen gleich, weil skript_schreiben die Nummern daraus liest
    return [f"Szene {n}: {gruende[i] if i < len(gruende) else p('nicht durch die Quelle gedeckt', 'not covered by the source')}"
            for i, n in enumerate(falsch)]


AUFTRAGSCHECK = """Du prüfst, ob ein Reel-Skript den Auftrag eines Nutzers erfüllt.
Auftrag des Nutzers:
\"\"\"{auftrag}\"\"\"
Antworte "passt": false NUR bei deutlichen Verstößen: anderes Thema als verlangt, etwas, das der Nutzer ausschließt,
ein ganz anderer Ton oder eine ganz andere Zielgruppe als verlangt, eine andere Erzählweise als ausdrücklich verlangt.
Achtung bei eng gefassten Themen: Nennt der Auftrag eine bestimmte Art von Geschichte (z.B. nur ungelöste Rätsel,
nur Tiere, nur eine Epoche, nur ein Land), muss der KERN dieser Geschichte genau dazu gehören. Ein bloß verwandtes
Thema reicht nicht (Beispiel: Auftrag "ungelöste Rätsel der Geschichte", Skript erzählt einen bekannten Feldzug
ohne offenes Rätsel = "passt": false).
Kleinigkeiten, Stil und Formulierungen sind KEIN Verstoß.
Antworte NUR mit JSON: {{"passt": true, "grund": "kurz"}}"""

AUFTRAGSCHECK_EN = """You check whether a Reel script fulfils a user's brief.
The user's brief:
\"\"\"{auftrag}\"\"\"
Answer "passt": false ONLY for clear violations: a different topic than requested, something the user excludes,
a completely different tone or audience than requested, a different storytelling style than explicitly requested.
Careful with narrow topics: if the brief names a specific kind of story (e.g. only unsolved mysteries, only
animals, only one era, only one country), the CORE of this story must belong to exactly that. A merely related
topic is not enough (example: brief "unsolved mysteries of history", script tells a well-known military campaign
without any open mystery = "passt": false).
Details, style and wording are NOT violations.
Answer ONLY with JSON: {{"passt": true, "grund": "short"}}"""


def auftragscheck(skript, auftrag, chat, modell):
    """Leer, wenn das Skript zum Auftrag des Nutzers passt, sonst der Grund. Ohne Antwort gilt es als passend."""
    if not str(auftrag or "").strip():
        return ""
    teile = [skript["hook"]["text"]] + [x["text"] for x in skript["szenen"]] + [skript.get("frage", "")]
    nachrichten = [{"role": "system", "content": p(AUFTRAGSCHECK, AUFTRAGSCHECK_EN).format(auftrag=auftrag[:1500])},
                   {"role": "user", "content": "\n".join(teile)}]
    try:
        daten = _json_aus(chat(nachrichten, modell))
    except KitFehler:
        raise
    except Exception:  # noqa: BLE001 - Prüfung nicht möglich, dann gilt das Skript
        return ""
    if daten.get("passt", True) is False:
        return str(daten.get("grund") or p("passt nicht zum Auftrag", "does not fit the brief"))[:200]
    return ""


def skript_schreiben(g, titel, text, chat=None, quelle="wikipedia"):
    """Gibt (skript, None) oder (None, Grund) zurück. Bei quelle="fiktion" ist text die Anregung."""
    fremd = _fremdsprachig(text)
    hinweis = p(" Der Text ist in einer anderen Sprache: schreibe trotzdem auf DEUTSCH und übersetze genau.",
                " The text is in another language: still write in ENGLISH and translate accurately.") if fremd else ""
    if quelle in ("fiktion", "wissen", "nacherzaehlung"):
        nutzer = text
    elif quelle == "eigene_quelle":
        nutzer = p(f"Abschnitt aus der Quelle „{titel}“:", f'Section from the source "{titel}":') + hinweis \
            + f"\n\n{text}"
    elif quelle == "wissen_text":
        nutzer = p(f'Ungefähres Thema (darf frei angepasst werden): {titel}\n'
                   'Steht dazu nichts im Artikel, wähle einfach die staunenswertesten Fakten AUS DEM ARTIKEL '
                   f'und gib dem Reel einen passenden neuen "titel".\n\nArtikel:\n\n{text}',
                   f'Rough topic (may be adapted freely): {titel}\n'
                   'If the article says nothing about it, simply pick the most amazing facts FROM THE ARTICLE '
                   f'and give the Reel a fitting new "titel".{hinweis}\n\nArticle:\n\n{text}')
    elif quelle == "nacherzaehlung_text":
        nutzer = p(f'Originaltext "{titel}":', f'Original text "{titel}":') + hinweis + f"\n\n{text}"
    elif quelle == "eigene_texte":
        nutzer = p(f'Text des Nutzers "{titel}".', f'User\'s text "{titel}".') + f"{hinweis}\n\n{text}"
    else:
        nutzer = p(f'Wikipedia-Artikel "{titel}".', f'Wikipedia article "{titel}".') + f"{hinweis}\n\n{text}"
    nachrichten = [{"role": "system", "content": system_prompt(g["thema"] or p("Spannende Geschichten",
                                                                               "Fascinating stories"), quelle,
                                                               g.get("szenen", 6), g.get("beschreibung", ""))},
                   {"role": "user", "content": nutzer}]
    if chat is None:
        if g["text_ki"] == "claude":
            modelle, chat = ["claude"], lambda n, _m: _claude_chat(n)
        else:
            modelle, chat = textmodelle(), _cf_oder_pollinations
    else:
        modelle = ["test"]
    fehler = []
    bilder_gefragt = auftrag_gefragt = False
    for modell in modelle:
        for _ in range(2):
            try:
                skript = _json_aus(chat(nachrichten, modell))
            except KitFehler:
                raise
            except Exception as exc:  # noqa: BLE001 - nochmal bzw. nächstes Modell versuchen
                fehler.append(f"{modell}: {exc}")
                if "HTTP 4" in str(exc) and "429" not in str(exc):
                    break  # Modell nicht verfügbar
                continue
            if not skript.get("geeignet", True):
                return None, PASST_NICHT + f": {skript.get('grund', '')}"
            probleme = pruefen(skript, g.get("szenen", 6))
            if not probleme and not bilder_gefragt:
                probleme = bild_probleme(skript)
                bilder_gefragt = bool(probleme)
            if not probleme and quelle in GEPRUEFTE_QUELLEN:
                falsch = faktencheck(skript, text, chat, modell)
                nummern = {int(m) for m in re.findall(r"^Szene (\d+):", "\n".join(falsch), re.MULTILINE)}
                rest = [x for i, x in enumerate(skript["szenen"], 1) if i not in nummern]
                letzte = len(skript["szenen"])
                if falsch and 0 not in nummern and letzte not in nummern \
                        and len(rest) >= max(4, g.get("szenen", 6) - 1):
                    # Beanstandete Szenen einfach weglassen statt neu schreiben: sicher und spart Kontingent.
                    # Nicht bei der letzten Szene (sonst fehlt der Geschichte das Ende) und nicht, wenn sie
                    # dadurch zu kurz wird: dann lieber einmal neu schreiben lassen
                    print(t(f"  Faktencheck: Szene(n) {sorted(nummern)} weggelassen",
                            f"  Fact check: left out scene(s) {sorted(nummern)}"))
                    skript["szenen"] = rest
                    falsch = []
                if falsch:
                    print(t("  Faktencheck: ", "  Fact check: ") + "; ".join(falsch)[:300])
                    probleme = [t("Diese Aussagen stimmen nicht mit dem Quelltext überein, nur Fakten aus dem Text "
                                  "verwenden: ", "These statements do not match the source text, use only facts "
                                  "from the text: ") + "; ".join(falsch)]
            if not probleme and g.get("beschreibung"):
                grund = auftragscheck(skript, g["beschreibung"], chat, modell)
                if grund and auftrag_gefragt:
                    print(t("  Passt nicht zum Auftrag: ", "  Does not fit the brief: ") + grund)
                    return None, PASST_NICHT + f": {grund}"
                if grund:  # einmal neu schreiben lassen, mit dem Grund
                    auftrag_gefragt = True
                    print(t("  Auftrag nicht erfüllt, schreibe neu: ", "  Brief not met, rewriting: ") + grund)
                    probleme = [p("Das Skript erfüllt den Auftrag des Nutzers nicht: ", "The script does not meet the "
                                  "user's brief: ") + grund + p(". Schreibe es so, dass es genau zum Auftrag passt",
                                                                 ". Rewrite it so it fits the brief exactly")]
            if not probleme:
                skript = aufraeumen(skript)
                if g.get("lektorat", True):
                    from . import lektorat

                    pruef_text = text if quelle in GEPRUEFTE_QUELLEN or quelle == "eigene_texte" else None
                    skript = aufraeumen(lektorat.lektorieren(skript, chat, modell, pruef_text, g.get("szenen", 6),
                                                             auftrag=g.get("beschreibung", "")))
                return skript, None
            fehler.append(f"{modell}: {'; '.join(probleme[:2])}")
            nachrichten = nachrichten[:2] + [
                {"role": "assistant", "content": json.dumps(skript, ensure_ascii=False)},
                {"role": "user", "content": p("Bitte korrigieren: ", "Please fix: ") + "; ".join(probleme)
                 + p(". Nur JSON.", ". JSON only.")}]
    return None, t("KI-Fehler: ", "AI error: ") + " | ".join(fehler[-3:])


PASST_NICHT = t("passt nicht", "does not fit")


def _fremdsprachig(text):
    """True, wenn ein Quelltext überwiegend nicht in der Inhaltssprache ist (z.B. ein englischer Artikel)."""
    from .sprache import FUNKTIONSWOERTER

    woerter = re.findall(r"[^\W\d_]+", text[:3000].lower())
    eigene = FUNKTIONSWOERTER[INHALT]
    zaehlen = {code: sum(w in (menge - eigene) for w in woerter) for code, menge in FUNKTIONSWOERTER.items()
               if code != INHALT}
    eigen = sum(w in eigene for w in woerter)
    return max(zaehlen.values()) > max(3, eigen)


IDEEN = {
    "wikipedia": ('Nenne {n} konkrete Titel von DEUTSCHEN Wikipedia-Artikeln (genau wie der Artikeltitel), über die '
                  'man eine spannende kurze, wahre Geschichte erzählen kann und die genau zum Auftrag des Nutzers passen. '
                  'Nur einzelne Ereignisse, Orte, Fälle, Personen, Entdeckungen oder Erzählungen, keine Oberbegriffe und '
                  'keine Listen, keine lebenden Privatpersonen. JSON: {{"ideen": [{{"titel": "..."}}]}}'),
    "nacherzaehlung": ('Nenne {n} bekannte, überlieferte Geschichten (Sagen, Mythen, Märchen, Gleichnisse, Fabeln, '
                       'Legenden …) aus genau der Überlieferung, Kultur oder Sammlung, die der Auftrag des Nutzers '
                       'verlangt. In "stelle" die genaue Herkunft oder Fundstelle (Sammlung, Autor, Kapitel oder '
                       'Textstelle). Als "titel" den üblichen deutschen Titel.{bibel} '
                       'JSON: {{"ideen": [{{"titel": "...", "stelle": "..."}}]}}'),
    "wissen": ('Nenne {n} konkrete Themen für je ein kurzes Wissens-Reel, die genau zum Auftrag des Nutzers passen: '
               'Tipps, kleine Anleitungen oder überraschende Fakten, je nachdem, was der Auftrag verlangt. Jedes Thema '
               'ist EINE konkrete Sache, kein Oberbegriff. Keine Formate wie "Irrtümer" oder "Mythos und Wahrheit", '
               'keine Fragen an den Nutzer über seine eigenen Fotos oder Dinge. Geht es um Sachwissen, trage in '
               '"wikipedia" den Titel des DEUTSCHEN Wikipedia-Artikels ein, in dem genau diese Fakten stehen (der '
               'Artikel muss von genau dieser Sache handeln). Geht es um ein Reiseziel, trage in "reiseziel" den Ort '
               'oder die Region ein. Sonst beides leer lassen. '
               'JSON: {{"ideen": [{{"titel": "...", "wikipedia": "Artikeltitel oder leer", '
               '"reiseziel": "Ort oder leer"}}]}}'),
}

GLAUBENSWOERTER = re.compile(r"bibel|bible|biblisch|biblic|glaube|faith|christ|jesus|gott\b|god\b|gospel|evangeli|"
                             r"kirche|church|psalm|religi|biblia|bíblia|dios|deus|dieu|dio\b|kerk|bijbel|pismo|kościół|"
                             r"incil|tevrat", re.I)


def glaubensthema(beschreibung):
    """True, wenn der Auftrag des Nutzers von Glauben oder Bibel handelt. Nur dann erwähnen die KI-Anweisungen
    Bibelstellen (Wortlaut aus der beiliegenden Bibel), sonst bleiben sie themenneutral."""
    return bool(GLAUBENSWOERTER.search(str(beschreibung or "")))


def _bibel_regel(g):
    from . import bibel

    if not bibel.VERFUEGBAR or not glaubensthema(g.get("beschreibung") or g.get("thema")):
        return ""
    return p(' Bei Bibelgeschichten in "stelle" die genaue Bibelstelle (z.B. "Kapitel,Vers-Vers").',
             ' For Bible stories put the exact Bible reference in "stelle" (book chapter:verses).')


def ideen(g, art, bisher, chat=None, n=8, zufall=random):
    """Lässt die KI passende Ideen vorschlagen (Artikel, Geschichten oder Themen). Liste von Dicts, ggf. leer."""
    system = p("Du hilfst bei der Planung eines deutschsprachigen Instagram-Accounts.\n"
               f"Beschreibung des Accounts: {g.get('beschreibung') or g.get('thema')}\n"
               f"Thema: {g.get('thema', '')}\nAntworte NUR mit JSON.",
               "You help plan an English-language Instagram account.\n"
               f"Account description: {g.get('beschreibung') or g.get('thema')}\n"
               f"Topic: {g.get('thema', '')}\nAnswer ONLY with JSON. Keep the JSON keys exactly as requested.")
    auftrag = p(IDEEN[art], IDEEN_EN[art]).format(n=n, bibel=_bibel_regel(g)) + p(
        " JEDE Idee muss eindeutig zum Auftrag des Nutzers passen, so wie er ihn formuliert hat, auch zu dem, was er "
        f"ausschließt. Auftrag: {g.get('beschreibung') or g.get('thema')}",
        " EVERY idea must clearly fit the user's brief as written, including what it excludes. "
        f"Brief: {g.get('beschreibung') or g.get('thema')}")
    if bisher:
        auftrag += p(" Diese gab es schon, schlage andere vor: ", " These were already used, suggest others: ") \
            + "; ".join(list(bisher)[-60:])
    nachrichten = [{"role": "system", "content": system}, {"role": "user", "content": auftrag}]
    if chat is None:
        if g.get("text_ki") == "claude":
            modelle, chat = ["claude"], lambda nn, _m: _claude_chat(nn)
        else:
            modelle, chat = textmodelle(), _cf_oder_pollinations
    else:
        modelle = ["test"]
    for modell in modelle:
        try:
            daten = _json_aus(chat(nachrichten, modell))
        except KitFehler:
            raise
        except Exception as exc:  # noqa: BLE001 - nächstes Modell
            print(t(f"  Ideen von {modell} fehlgeschlagen: {exc}", f"  Ideas from {modell} failed: {exc}"))
            continue
        liste = [i for i in (daten.get("ideen") or []) if isinstance(i, dict) and str(i.get("titel", "")).strip()]
        if liste:
            zufall.shuffle(liste)
            return liste
    return []


def _bisherige_titel(verlauf, praefix):
    return [m.removeprefix(praefix) for m in verlauf.get("wiki_benutzt", []) + verlauf.get("wiki_abgelehnt", [])
            if m.startswith(praefix)]


def _reiseartikel(ort):
    from . import wikimedia

    try:
        s = wikimedia.reiseartikel(ort)
    except Exception as exc:  # noqa: BLE001 - dann eben Wikipedia oder ohne Artikel
        print(t(f"  Wikivoyage nicht erreichbar ({type(exc).__name__})",
                f"  Wikivoyage not reachable ({type(exc).__name__})"))
        return None
    return (s[0], s[0], s[1], s[2]) if s else None


def _wissensartikel(titel, http=HTTP):
    """Wikipedia-Artikel als Faktenquelle für ein Wissens-Reel, oder None."""
    if not titel or len(titel) > 120:
        return None
    try:
        a = artikel(titel, http)
        if not a:
            treffer = [x for x in suchen(titel, WIKI, http, beste=True)[:3] if _titel_passt(x, titel)][:1]
            a = artikel(treffer[0], http) if treffer else None
    except Exception as exc:  # noqa: BLE001 - dann eben ohne Artikel
        print(t(f"  Wikipedia nicht erreichbar ({type(exc).__name__}), schreibe ohne Artikel",
                f"  Wikipedia not reachable ({type(exc).__name__}), writing without an article"))
        return None
    return a if a and len(a[2]) >= 800 else None


def _wissen(g, verlauf, http=HTTP, chat=None, zufall=random):
    bisher = _bisherige_titel(verlauf, "wissen:")
    vorschlaege = ideen(g, "wissen", bisher, chat, zufall=zufall)
    if not vorschlaege:
        vorschlaege = [{"titel": zufall.choice(g["suchbegriffe"] or [g["thema"] or p("Tipps zum Thema",
                                                                                      "Tips on the topic")])}]
    vorschlaege.sort(key=lambda i: 0 if (i.get("wikipedia") or i.get("reiseziel")) else 1)
    for idee in vorschlaege[:3]:
        titel = str(idee["titel"]).strip()[:120]
        if titel in bisher:
            continue
        projekt, a = "wikipedia", None
        reise = str(idee.get("reiseziel") or "").strip() if reisethema(g.get("beschreibung", "")) else ""
        if reise:
            projekt, a = "wikivoyage", _reiseartikel(reise)
        if not a:
            projekt, a = "wikipedia", _wissensartikel(str(idee.get("wikipedia") or "").strip(), http)
        if a:  # Sachwissen: Fakten aus Wikipedia/Wikivoyage statt aus dem Gedächtnis der KI
            skript, grund = skript_schreiben(g, titel, a[2][:9000], chat, quelle="wissen_text")
            quelle = a[1]
        else:
            skript, grund = skript_schreiben(g, titel, p(f"Schreibe ein Wissens-Reel zum Thema: {titel}.",
                                                         f"Write a knowledge Reel on the topic: {titel}."), chat,
                                             quelle="wissen")
            quelle = ""
        if skript:
            skript.update(quelle_art="wissen", quelle=quelle, titel=skript.get("titel") or titel,
                          merken=list(dict.fromkeys([f"wissen:{titel}", f"wissen:{skript.get('titel') or titel}"])),
                          quelle_projekt=projekt if quelle else "")
            print(f"+ {titel}: " + GESCHRIEBEN)
            return skript
        print(f"- {titel}: {grund}")
    raise KitFehler(t("Die KI konnte gerade kein Wissens-Reel schreiben. Beim nächsten Lauf neuer Versuch.",
                      "The AI could not write a knowledge Reel right now. The next run tries again."))


GESCHRIEBEN = t("Skript geschrieben", "script written")


ARTIKEL = r"die|der|das|ein|eine|the|a|an|il|lo|la|le|gli|i|l|el|los|las|un|una|uno|les|o|os|as|um|uma|de|het|een"
KLEINWOERTER = set(ARTIKEL.split("|")) | {"di", "da", "del", "della", "dei", "e", "y", "et", "and", "und", "of", "von",
                                          "des", "du", "do", "dos", "das", "en", "in", "im", "al", "sul", "nel", "van"}


REISEWOERTER = re.compile(r"reise|urlaub|travel|trip|tourism|viagg|turism|vacanz|viaj|turismo|vacaciones|voyage|"
                          r"tourisme|vacances|viagem|férias|reis|vakantie|podróż|wakacje|seyahat|tatil|städte|"
                          r"cities|città|ciudades|villes|cidades|ausflug|sehenswürdig|sightseeing", re.I)


def reisethema(beschreibung):
    """Wikivoyage (Reiseführer) nur als Quelle, wenn die Seite wirklich ums Reisen geht."""
    return bool(REISEWOERTER.search(str(beschreibung or "")))


def _titel_kern(t):
    x = re.sub(r"\(.*?\)", " ", t.lower()).replace("'", " ").replace("’", " ")
    x = re.sub(rf"^({ARTIKEL})\s+", "", x.strip())
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]|_", "", x)).strip()


def _titel_passt(gefunden, gesucht):
    import difflib

    a, b = _titel_kern(gefunden), _titel_kern(gesucht)
    if not a or not b:
        return False
    if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75:
        return True
    # "Delfine" passt zu "Delfine (Gattung)", aber nicht zu "Wal- und Delfinschutz-Forum"
    kurz, lang = sorted((a, b), key=len)
    if lang.startswith(kurz) and len(kurz) >= 0.6 * len(lang):
        return True
    # Vorschlag ist eine Beschreibung, der Artikel heißt kürzer: "Miracolo di san Gennaro" passt zu
    # "La leggenda di San Gennaro e il miracolo del sangue" (alle Wörter des Titels kommen im Vorschlag vor)
    wa = {w for w in a.split() if w not in KLEINWOERTER}
    wb = {w for w in b.split() if w not in KLEINWOERTER}
    return len(wa) >= 2 and wa <= wb


def _originaltext(titel, herkunft):
    """Originaltext einer überlieferten Geschichte von Wikisource, oder None."""
    from . import wikimedia

    try:
        return wikimedia.originaltext(titel, herkunft)
    except Exception as exc:  # noqa: BLE001 - dann aus dem Wissen der KI
        print(t(f"  Wikisource nicht erreichbar ({type(exc).__name__}), erzähle ohne Originaltext",
                f"  Wikisource not reachable ({type(exc).__name__}), retelling without original text"))
        return None


def _nacherzaehlung(g, verlauf, chat=None, zufall=random):
    from . import bibel

    bisher = _bisherige_titel(verlauf, "erz:")
    vorschlaege = ideen(g, "nacherzaehlung", bisher, chat, zufall=zufall)
    if not vorschlaege:
        raise KitFehler(t("Die KI hat gerade keine passende Geschichte vorgeschlagen. Beim nächsten Lauf neuer Versuch.",
                          "The AI did not suggest a fitting story right now. The next run tries again."))
    for idee in vorschlaege[:4]:
        titel = str(idee["titel"]).strip()[:120]
        stelle = str(idee.get("stelle") or "").strip()[:80]
        if not bibel.ist_stelle(stelle):  # Herkunft kurz halten: "Charles Perrault (französisches ...)" -> "Charles Perrault"
            stelle = re.split(r"[(;,]", stelle)[0].strip()[:50]
        if titel in bisher:
            continue
        original = bibel.text(stelle) if bibel.ist_stelle(stelle) else None
        projekt = "bibel" if original else ""
        artikel_titel = ""
        if not original:
            quelltext = _originaltext(titel, stelle)
            if quelltext:
                original, projekt = (stelle or quelltext[0], quelltext[1][:9000]), "wikisource"
        if not original:  # kein Originaltext: Inhaltsangabe aus Wikipedia, damit die Handlung stimmt
            a = None
            for suchtitel in dict.fromkeys(t for t in (titel, stelle) if t and not bibel.ist_stelle(t)):
                kandidat = _wissensartikel(suchtitel, HTTP)
                if kandidat and (_titel_passt(kandidat[1], titel) or _titel_passt(kandidat[1], suchtitel)):
                    a = kandidat
                    break
                if kandidat:
                    print(t(f"  Wikipedia-Artikel „{kandidat[1]}“ passt nicht zu „{suchtitel}“",
                            f'  Wikipedia article "{kandidat[1]}" does not match "{suchtitel}"'))
            if a:
                original, projekt, artikel_titel = (stelle, a[2][:9000]), "wikipedia", a[1]
        if not original and idee is not vorschlaege[:4][-1]:
            print(t(f"- {titel}: keine verlässliche Vorlage gefunden, nehme die nächste Idee",
                    f"- {titel}: no reliable source found, taking the next idea"))
            continue
        if original:
            stelle, text = original
            skript, grund = skript_schreiben(g, f"{titel} ({stelle})" if stelle else titel, text, chat,
                                             quelle="nacherzaehlung_text")
        else:
            auftrag = p(f"Erzähle diese Geschichte nach: {titel}", f"Retell this story: {titel}") + (
                p(f" (Herkunft: {stelle}).", f" (origin: {stelle}).") if stelle else ".")
            skript, grund = skript_schreiben(g, titel, auftrag, chat, quelle="nacherzaehlung")
        if skript:
            skript.update(quelle_art="nacherzaehlung", quelle=stelle, titel=titel, merken=[f"erz:{titel}"],
                          quelle_projekt=projekt, quelle_artikel=artikel_titel)
            print(f"+ {titel} ({stelle or t('überliefert', 'traditional')}): " + GESCHRIEBEN)
            return skript
        print(f"- {titel}: {grund}")
        if grund.startswith(PASST_NICHT):
            verlauf["wiki_abgelehnt"] = (verlauf.get("wiki_abgelehnt", []) + [f"erz:{titel}"])[-500:]
    raise KitFehler(t("Gerade ließ sich keine Geschichte nacherzählen. Beim nächsten Lauf neuer Versuch.",
                      "No story could be retold right now. The next run tries again."))


def _eigene_quellen(g, verlauf, chat=None):
    from . import eigene_quellen

    benutzt = {m.removeprefix("quelle:") for m in verlauf.get("wiki_benutzt", []) + verlauf.get("wiki_abgelehnt", [])
               if m.startswith("quelle:")}
    for _ in range(3):
        name, text, kennung = eigene_quellen.naechster_abschnitt(benutzt)
        anzeige = eigene_quellen.anzeigename(name)
        skript, grund = skript_schreiben(g, anzeige, text, chat, quelle="eigene_quelle")
        if skript:
            skript.update(quelle_art="eigene_quellen", quelle=anzeige, merken=[f"quelle:{kennung}"])
            print(f"+ {anzeige} ({t('Abschnitt', 'section')} {kennung}): " + GESCHRIEBEN)
            return skript
        print(f"- {anzeige} ({t('Abschnitt', 'section')} {kennung}): {grund}")
        benutzt.add(kennung)
        verlauf["wiki_abgelehnt"] = (verlauf.get("wiki_abgelehnt", []) + [f"quelle:{kennung}"])[-500:]
    raise KitFehler(t("Aus deinen eigenen Quellen ließ sich gerade kein Reel schreiben. Beim nächsten Lauf neuer Versuch.",
                      "No Reel could be written from your own sources right now. The next run tries again."))


def neue_geschichte(g, verlauf, http=HTTP, chat=None, zufall=random):
    """Wählt je nach Einstellung die Quelle."""
    if g.get("quelle") == "eigene_quellen":
        return _eigene_quellen(g, verlauf, chat)
    if g.get("quelle") == "wissen":
        return _wissen(g, verlauf, http, chat, zufall)
    if g.get("quelle") == "nacherzaehlung":
        return _nacherzaehlung(g, verlauf, chat, zufall)
    if g.get("quelle") == "fiktion":
        return _fiktion(g, verlauf, chat, zufall)
    if g.get("quelle") == "eigene_texte":
        return _eigener_text(g, verlauf, chat)
    return _wikipedia(g, verlauf, http, chat, zufall)


def _fiktion(g, verlauf, chat=None, zufall=random):
    bisher = [m.removeprefix("fiktion:") for m in verlauf.get("wiki_benutzt", []) if m.startswith("fiktion:")]
    motiv = zufall.choice(g["suchbegriffe"] + g["suchbegriffe_englisch"] or [g["thema"]])
    auftrag = p(f"Schreibe eine neue, frei erfundene Geschichte. Anregung: {motiv}.",
                f"Write a new, completely fictional story. Inspiration: {motiv}.")
    if bisher:
        auftrag += p(" Diese Geschichten gab es schon, schreibe etwas deutlich anderes: ",
                     " These stories were already used, write something clearly different: ") + "; ".join(bisher[-40:])
    skript, grund = skript_schreiben(g, "", auftrag, chat, quelle="fiktion")
    if not skript:
        raise KitFehler(t(f"Die KI konnte keine Geschichte schreiben ({grund}). Beim nächsten Lauf neuer Versuch.",
                          f"The AI could not write a story ({grund}). The next run tries again."))
    titel = str(skript.get("titel") or skript["hook"]["text"]).replace("*", "").strip()[:80]
    skript.update(quelle_art="fiktion", quelle="", titel=titel, merken=[f"fiktion:{titel}"])
    print(t(f"+ {titel}: fiktive Geschichte geschrieben", f"+ {titel}: fictional story written"))
    return skript


def eigene_texte_laden(pfad=EIGENE_TEXTE):
    """Liest inhalte/geschichten.txt: Texte getrennt durch eine Zeile mit ---, erste Zeile = Titel.
    Zeilen, die mit # beginnen, sind Kommentare. Gibt Liste von (id, titel, text) zurück."""
    if not os.path.exists(pfad):
        return []
    with open(pfad, encoding="utf-8-sig") as f:
        zeilen = [z.rstrip() for z in f if not z.lstrip().startswith("#")]
    texte, block = [], []
    for z in zeilen + ["---"]:
        if z.strip() == "---":
            inhalt = "\n".join(block).strip()
            if inhalt:
                titel, _, rest = inhalt.partition("\n")
                texte.append(("text:" + hashlib.sha1(inhalt.encode()).hexdigest()[:12], titel.strip(),
                              (rest.strip() or titel.strip())))
            block = []
        else:
            block.append(z)
    return texte


def _eigener_text(g, verlauf, chat=None):
    texte = eigene_texte_laden()
    if not texte:
        raise KitFehler(t("quelle ist \"eigene_texte\", aber in inhalte/geschichten.txt steht noch kein Text. "
                          "Schreib dort deine Geschichten hinein (getrennt durch eine Zeile mit ---).",
                          "source is \"own_texts\", but content/stories.txt has no text yet. "
                          "Write your stories there (separated by a line with ---)."))
    benutzt = set(verlauf.get("wiki_benutzt", [])) | set(verlauf.get("wiki_abgelehnt", []))
    offen = [t for t in texte if t[0] not in benutzt]
    if not offen:
        raise KitFehler(t("Alle Texte aus inhalte/geschichten.txt wurden schon gepostet. Füge neue hinzu.",
                          "All texts from content/stories.txt have been posted already. Add new ones."))
    for tid, titel, text in offen[:MAX_ARTIKEL_PRO_LAUF]:
        skript, grund = skript_schreiben(g, titel, text, chat, quelle="eigene_texte")
        if skript:
            skript.update(quelle_art="eigene_texte", quelle="", titel=titel, merken=[tid])
            print(f"+ {titel}: " + GESCHRIEBEN)
            return skript
        print(f"- {titel}: {grund}")
        if grund.startswith(PASST_NICHT):
            verlauf["wiki_abgelehnt"] = (verlauf.get("wiki_abgelehnt", []) + [tid])[-500:]
    raise KitFehler(t("Aus deinen Texten ließ sich gerade kein Skript schreiben. Beim nächsten Lauf neuer Versuch.",
                      "No script could be written from your texts right now. The next run tries again."))


def _titel_ohne_sprache(schluessel):
    return _sprache(schluessel)[1]


def _wikipedia(g, verlauf, http=HTTP, chat=None, zufall=random):
    """Sucht einen unbenutzten Artikel und schreibt das Skript. Markiert NICHTS als benutzt
    (das passiert erst nach dem Posten); gibt die zu merkenden Artikel-Schlüssel mit."""
    benutzt = set(verlauf.get("wiki_benutzt", [])) | set(verlauf.get("wiki_abgelehnt", []))
    versucht = []

    def vorschlaege():
        bisher = [b for b in benutzt if ":" not in b or b.startswith(("en:", "de:"))][-60:]
        return [str(i["titel"]).strip() for i in ideen(g, "wikipedia", bisher, chat, n=10, zufall=zufall)]

    for schluessel in kandidaten(g, benutzt, http, zufall, vorschlaege):
        if len(versucht) >= MAX_ARTIKEL_PRO_LAUF:
            break
        if schluessel in versucht:
            continue
        versucht.append(schluessel)
        a = artikel(schluessel, http)
        if not a and _sprache(schluessel)[0] == WIKI:  # kein exakter Titel (z.B. KI-Vorschlag): suchen
            gesucht = _titel_ohne_sprache(schluessel)
            # nur einen Treffer nehmen, der wirklich so heißt: der beste Suchtreffer ist oft ein ganz anderes
            # Thema ("La expedición de la Joyeuse" → "Expedición francesa de Saint-Domingue")
            treffer = [x for x in suchen(gesucht, WIKI, http, beste=True)[:5]
                       if _titel_passt(_titel_ohne_sprache(x), gesucht)][:1]
            a = artikel(treffer[0], http) if treffer and treffer[0] not in benutzt else None
        if not a or len(a[2]) < MIN_ZEICHEN:
            print(t(f"- {schluessel}: übersprungen (zu kurz)", f"- {schluessel}: skipped (too short)"))
            continue
        echt, titel, text, url, andere = a
        if andere & benutzt or echt in benutzt:
            continue
        skript, grund = skript_schreiben(g, titel, text, chat)
        if not skript:
            print(f"- {titel}: {grund}")
            benutzt.add(echt)  # in diesem Lauf nicht noch einmal
            verlauf["wiki_abgelehnt"] = (verlauf.get("wiki_abgelehnt", []) + [echt])[-500:]
            continue
        skript.update(quelle_art="wikipedia", quelle=url, titel=titel, merken=sorted({schluessel, echt} | andere))
        print(f"+ {titel}: " + GESCHRIEBEN)
        return skript
    raise KitFehler(t("Keine passende Wikipedia-Geschichte gefunden. Beim nächsten Lauf wird es erneut versucht. "
                      "Passiert das öfter: in einstellungen.yml unter geschichten → startartikel konkrete Artikel "
                      "eintragen oder eine andere Quelle wählen (z.B. \"wissen\" oder \"nacherzaehlung\").",
                      "No fitting Wikipedia story found. The next run tries again. If this happens often: enter "
                      "specific articles under stories → start_articles in einstellungen.yml or choose another "
                      "source (e.g. \"knowledge\" or \"retelling\")."))
