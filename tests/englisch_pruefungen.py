"""Prüfungen für das englische Kit. Läuft in einem eigenen Prozess mit KIT_SPRACHE=en (siehe test_englisch.py),
weil die Sprache beim Start des Kits festgelegt wird."""
import json
import os

import pytest
import yaml

from autopilot import bibel, einstellungen, geschichten, inhalte, reels, sprecher, sprueche, wikimedia
from autopilot.sprache import EN, falsche_sprache, t

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))


class Wikimedia:
    """Falsches englisches Wikiquote/Wikisource/Wikivoyage/Wikipedia."""

    SEITEN = {  # noqa: RUF012
        "wikiquote": {
            "Marcus Aurelius": (
                "Marcus Aurelius was a Roman emperor.\n\n== Quotes ==\n=== Meditations ===\n"
                "The happiness of your life depends upon the quality of your thoughts.\n"
                "Book V, 16\n"
                "Waste no more time arguing about what a good man should be. Be one.\n"
                "Book X, 16\n\n== Misattributed ==\n"
                "Everything we hear is an opinion, not a fact, and that is always the case.\n\n"
                "== Quotes about Marcus Aurelius ==\nHe was the best of emperors and a fine man indeed.\n"),
            "English proverbs": "== A ==\nA stitch in time saves nine.\nActions speak louder than words.\n",
        },
        "wikivoyage": {"Lisbon": "Lisbon is the capital of Portugal. The old quarter Alfama is hilly. " * 20},
        "wikipedia": {"Mary Celeste": "Mary Celeste was a brigantine merchant ship discovered adrift. " * 60},
    }

    def get(self, url, params=None, timeout=None):
        assert "//en." in url, url  # das englische Kit fragt nur die englischen Wikis
        projekt = url.split("//en.")[1].split(".org")[0]
        seiten = self.SEITEN.get(projekt, {})

        class A:
            status_code, ok = 200, True

            def __init__(s, d):
                s.d = d

            def json(s):
                return s.d

            def raise_for_status(s):
                pass
        if params.get("list") == "search":
            treffer = [x for x in seiten if params["srsearch"].split(" ")[0].lower() in x.lower()]
            return A({"query": {"search": [{"title": x} for x in treffer]}})
        titel = params["titles"]
        if titel not in seiten:
            return A({"query": {"pages": [{"title": titel, "missing": True}]}})
        return A({"query": {"pages": [{"title": titel, "extract": seiten[titel],
                                       "fullurl": f"https://en.{projekt}.org/wiki/{titel}", "langlinks": []}]}})


@pytest.fixture(autouse=True)
def _kein_internet(monkeypatch):
    monkeypatch.setattr(wikimedia, "HTTP", Wikimedia())
    monkeypatch.setattr(geschichten, "HTTP", Wikimedia())


SKRIPT = {
    "geeignet": True, "titel": "The Prodigal Son",
    "hook": {"text": "He wasted everything and still came *home*.", "bild": "lonely road at dawn"},
    "szenen": [{"text": "A young man asks his father for his inheritance and travels to a distant "
                        + ("*country*." if i == 0 else "country."),
                "bild": "young man leaving a farm"} for i in range(6)],
    "frage": "Would you have forgiven him?",
    "hashtags": ["#bible", "#faith"],
}


def test_sprache_ist_englisch():
    assert EN and t("Hallo", "Hello") == "Hello"
    assert t("x", "Check einstellungen.yml") == "Check settings.yml"


def test_englische_einstellungen_werden_gelesen():
    with open(os.path.join(ROOT, "_en", "settings.yml"), encoding="utf-8") as f:
        roh = yaml.safe_load(f)
    roh["instagram_name"] = "my_page"
    roh["account"]["description"] = "Bible stories retold for young adults"
    roh["content_type"] = "stories"
    roh["stories"]["source"] = "retelling"
    roh["stories"]["mood"] = "dark"
    roh["stories"]["voice"] = "off"
    roh["account"]["image_style"] = "watercolor"
    roh["schedule"]["reel"]["days"] = ["Monday", "fri"]
    cfg = einstellungen.pruefen(roh)
    assert cfg["inhaltsart"] == "geschichten" and cfg["geschichten"]["quelle"] == "nacherzaehlung"
    assert cfg["geschichten"]["stimmung"] == "duester" and cfg["geschichten"]["sprecher"] == "aus"
    assert cfg["bild_look"] == "aquarell" and cfg["plan"]["reel"]["tage"] == [0, 4]
    assert cfg["texte"]["quelle"] == "ki" and cfg["bildpost"] == "ki_mit_text"


def test_englische_fehlermeldungen():
    with pytest.raises(einstellungen.KitFehler, match="Enter your Instagram username"):
        einstellungen.pruefen({"instagram_name": "your_account_name"})
    with pytest.raises(einstellungen.KitFehler, match=r"texts → source must be"):
        einstellungen.pruefen({"instagram_name": "x", "texts": {"source": "nonsense"}})


def test_englische_bibel():
    assert bibel.wortlaut("Psalm 23:1") == ("Psalm 23:1", "The LORD is my shepherd; I shall lack nothing.")
    assert bibel.wortlaut("Ps 46,1")[1].startswith("God is our refuge and strength")
    assert bibel.wortlaut("Hebrews 11:1")[1].startswith("Now faith is")
    assert bibel.text("Luke 15")[0] == "Luke 15"


def test_zitat_bibelvers_im_wortlaut_der_web():
    cfg = {"texte": {"quelle": "zitate", "thema": "", "stil": "", "text_ki": "cloudflare"},
           "beschreibung": "Bible verses"}
    antwort = {"text": "The Lord is my shepherd", "stelle": "Psalm 23:1", "autor": "", "kategorie": "Trust",
               "hashtags": ["#Bible", "#faith"], "bild": "green pasture"}
    e = sprueche.ki_spruch(cfg, {}, chat=lambda n, m: json.dumps(antwort))
    assert e["text"] == "The LORD is my shepherd; I shall lack nothing." and e["autor"] == "Psalm 23:1"
    assert e["hashtags"] == ["#bible", "#faith"]


def test_zitat_wird_auf_englischem_wikiquote_geprueft():
    cfg = {"texte": {"quelle": "zitate", "thema": "", "stil": "", "text_ki": "cloudflare"},
           "beschreibung": "Stoic philosophy"}
    antworten = iter([
        json.dumps({"text": "Everything we hear is an opinion, not a fact.", "autor": "Marcus Aurelius",
                    "kategorie": "x", "hashtags": [], "bild": "x"}),
        json.dumps({"text": "Waste no more time arguing about what a good man should be. Be one.",
                    "autor": "Marcus Aurelius", "kategorie": "x", "hashtags": [], "bild": "x"}),
    ])
    gesehen = []

    def chat(n, m):
        gesehen.append(n[-1]["content"])
        return next(antworten)

    e = sprueche.ki_spruch(cfg, {}, chat=chat)
    assert "not documented on Wikiquote" in gesehen[1]
    assert "Everything we hear" not in gesehen[1]  # Abschnitt "Misattributed" nie anbieten
    assert "Book V" not in gesehen[1]  # Quellenzeilen sind keine Zitate
    assert e["autor"] == "Marcus Aurelius" and e["text"].startswith("Waste no more time")


def test_sprichwort_auf_englisch():
    cfg = {"texte": {"quelle": "zitate", "thema": "", "stil": "", "text_ki": "cloudflare"}, "beschreibung": "x"}
    antwort = {"text": "Actions speak louder than words", "autor": "Proverb", "kategorie": "x", "hashtags": [],
               "bild": "x"}
    e = sprueche.ki_spruch(cfg, {}, chat=lambda n, m: json.dumps(antwort))
    assert e["text"] == "Actions speak louder than words." and e["autor"] == "Proverb"


def test_englische_anweisungen_an_die_ki():
    gesehen = []
    antwort = {"text": "Small steps every day build a life you are proud of.", "kategorie": "x",
               "hashtags": ["#motivation"], "bild": "sunrise"}

    def chat(n, m):
        gesehen.append(n)
        return json.dumps(antwort)

    cfg = {"texte": {"quelle": "ki", "thema": "", "stil": "", "text_ki": "cloudflare"}, "beschreibung": "Motivation"}
    sprueche.ki_spruch(cfg, {}, chat=chat)
    system = gesehen[0][0]["content"]
    assert "English-language Instagram account" in system and "deutsch" not in system.lower()
    assert geschichten.system_prompt("Space", "wissen_text").startswith("You write scripts")


def test_fakt_aus_englischer_wikipedia():
    cfg = {"texte": {"quelle": "fakten", "thema": "", "stil": "", "text_ki": "cloudflare"}, "beschreibung": "Ships"}
    antworten = iter([
        json.dumps({"ideen": [{"titel": "Mary Celeste"}]}),
        json.dumps({"text": "There it was found drifting without any crew on board.", "kategorie": "x",
                    "hashtags": [], "bild": "ship"}),
        json.dumps({"text": "The Mary Celeste was a merchant ship found adrift without its crew.",
                    "kategorie": "x", "hashtags": ["#ships"], "bild": "ship"}),
        json.dumps({"falsch": []}),
    ])
    gesehen = []

    def chat(n, m):
        gesehen.append(n[-1]["content"])
        return next(antworten)

    e = sprueche.fakt(cfg, {}, chat=chat, http=Wikimedia())
    assert "cannot be understood without context" in gesehen[2]
    assert e["autor"] == "Source: Wikipedia (Mary Celeste)"


def test_deutsche_saetze_werden_erkannt():
    assert falsche_sprache("Der Hund ist nicht mit dem Ball gelaufen.")
    assert not falsche_sprache("The dog did not die in the war, it ran home.")
    kaputt = json.loads(json.dumps(SKRIPT))
    kaputt["szenen"][2]["text"] = "Der junge Mann ist mit dem Geld in die Ferne gezogen und hat alles verloren."
    assert any("not in English" in p for p in geschichten.pruefen(kaputt))
    assert geschichten.pruefen(SKRIPT) == []


def test_nacherzaehlung_bibel_englisch():
    gesehen = []
    antworten = iter([json.dumps({"ideen": [{"titel": "The Prodigal Son", "stelle": "Luke 15:11-32"}]}),
                      json.dumps(SKRIPT), json.dumps({"falsch": []})])

    def chat(n, m):
        gesehen.append(n[-1]["content"])
        return next(antworten)

    g = {"quelle": "nacherzaehlung", "thema": "Bible", "beschreibung": "Bible stories", "szenen": 6,
         "suchbegriffe": [], "suchbegriffe_englisch": [], "text_ki": "cloudflare", "hashtags": []}
    skript = geschichten.neue_geschichte(g, {}, chat=chat)
    assert "A certain man had two sons" in gesehen[1]
    assert skript["quelle"] == "Luke 15:11–32"
    caption = reels.geschichten_caption({"geschichten": {"hashtags": []}}, skript)
    assert "Retold from Luke 15:11–32 (WEB)" in caption and "Images AI-generated." in caption


def test_wissen_reiseziel_englisch():
    antworten = iter([json.dumps({"ideen": [{"titel": "3 hidden spots in Lisbon", "reiseziel": "Lisbon"}]}),
                      json.dumps(SKRIPT), json.dumps({"falsch": []})])
    g = {"quelle": "wissen", "thema": "Travel", "beschreibung": "Travel tips", "szenen": 6, "suchbegriffe": [],
         "suchbegriffe_englisch": [], "text_ki": "cloudflare", "hashtags": []}
    skript = geschichten.neue_geschichte(g, {}, chat=lambda n, m: next(antworten))
    caption = reels.geschichten_caption({"geschichten": {"hashtags": []}}, skript)
    assert "Info: Wikivoyage (Lisbon)" in caption


def test_reel_abschluss_und_caption_englisch():
    teile = reels.segmente({"name_im_bild": "@my_page", "instagram_name": "my_page"}, SKRIPT)
    assert teile[-1]["unterzeile"] == "Follow @my_page for more"
    assert teile[-1]["sprechen"].endswith("Tell me in the comments.")
    cfg = {"hashtags_kategorie": {}, "hashtags_allgemein": ["#a"], "anzahl_hashtags": 1,
           "caption_vorlage": "{text}\n{author}\n\n{hashtags}"}
    caption = inhalte.caption_bauen(cfg, {"text": "Hello", "autor": "Proverb"})
    assert caption == "Hello\n— Proverb\n\n#a"


def test_englische_stimmen():
    assert sprecher.sprecher_waehlen("auto", "duester") == "christopher"
    assert sprecher.sprecher_waehlen("auto", "neutral") == "andrew"
    assert sprecher.stimmung_waehlen("auto", "creepy true horror stories") == "duester"
    assert sprecher.EDGE_STIMMEN["thomas"] == "en-GB-ThomasNeural" and sprecher.RUECKFALL == "libritts"
    assert sprecher.PROBE_TEXT.startswith("At midnight")
