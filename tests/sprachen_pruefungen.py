"""Prüfungen für weitere Inhaltssprachen. Läuft in einem eigenen Prozess mit KIT_INHALT=es bzw. pl
(siehe test_englisch.py), weil die Inhaltssprache beim Start des Kits festgelegt wird."""
import pytest

from autopilot import bibel, einstellungen, geschichten, reels, sprecher, sprueche
from autopilot.sprache import EN, INHALT, INHALT_NAME, c, falsche_sprache, p, t

SATZ = {"es": "El barco estaba intacto, pero no había nadie a bordo y la mesa seguía puesta.",
        "pl": "Statek był nienaruszony, ale na pokładzie nie było nikogo, a stół wciąż był nakryty."}
STIMME = {"es": "tomas", "pl": "zofia"}


def test_sprachen_getrennt():
    assert not EN and INHALT in ("es", "pl")
    assert t("Hallo", "Hello") == "Hallo"  # Meldungen bleiben deutsch
    assert c("Folge {name} für mehr", "Follow {name} for more", name="@x") != "Follow @x for more"
    assert "@x" in c("Folge {name} für mehr", "Follow {name} for more", name="@x")


def test_ki_anweisungen_in_der_inhaltssprache():
    system = geschichten.system_prompt("Thema", "wikipedia", 6, "Beschreibung")
    assert f"OUTPUT LANGUAGE: {INHALT_NAME.upper()}" in system
    assert "English-language" not in sprueche.SYSTEM and f"{INHALT_NAME}-language" in sprueche.SYSTEM
    assert "image description in English" in sprueche.SYSTEM  # Bildbeschreibungen bleiben englisch
    assert f"{INHALT_NAME} hashtags" in sprueche.SYSTEM
    ideen = p(geschichten.IDEEN["wikipedia"], geschichten.IDEEN_EN["wikipedia"])
    assert f"{INHALT_NAME.upper()} Wikipedia" in ideen
    assert "Bible" not in sprueche.SYSTEM_ZITATE  # themenneutral
    assert "Bible verses are NOT possible" in sprueche.bibel_regel("Versículos de la Biblia y fe")
    assert sprueche.bibel_regel("Recetas de cocina") == ""


def test_falsche_sprache_erkennen():
    assert not falsche_sprache(SATZ[INHALT])
    assert falsche_sprache("The ship was found drifting and the crew was gone without a trace.")
    assert falsche_sprache("Das Schiff war intakt, aber die Mannschaft war nicht mehr an Bord und das Essen stand da.")


def test_skriptpruefung_meldet_englisch_in_der_inhaltssprache():
    skript = {"hook": {"text": "The ship was found drifting and the crew was gone.", "bild": "ship"},
              "szenen": [{"text": SATZ[INHALT], "bild": "ship"} for _ in range(6)], "frage": "¿Tú qué crees?"}
    probleme = geschichten.pruefen(skript)
    assert any(f"not in {INHALT_NAME}" in x for x in probleme)


def test_stimmen_der_sprache():
    erlaubt = sprecher.erlaubte_sprecher()
    assert STIMME[INHALT] in erlaubt and "killian" not in erlaubt and "andrew" not in erlaubt
    assert sprecher.RUECKFALL == f"piper_{INHALT}"
    namen = [x[1] for x in sprecher.PROBEN]
    assert STIMME[INHALT] in namen and all(n in erlaubt for n in namen)
    assert sprecher.PROBE_TEXT != c("x", "At midnight you hear footsteps in the empty sanatorium.")


def test_stimme_einer_anderen_sprache_wird_erklaert():
    with pytest.raises(einstellungen.KitFehler, match="andere Sprache"):
        einstellungen.pruefen({"instagram_name": "konto", "inhaltsart": "geschichten",
                               "geschichten": {"sprecher": "killian", "quelle": "wissen"},
                               "account": {"beschreibung": "Test"}})
    cfg = einstellungen.pruefen({"instagram_name": "konto", "inhaltsart": "geschichten",
                                 "geschichten": {"sprecher": STIMME[INHALT], "quelle": "wissen"},
                                 "account": {"beschreibung": "Test"}})
    assert cfg["inhaltssprache"] == INHALT


def test_caption_und_abschluss_uebersetzt():
    cfg = einstellungen.pruefen({"instagram_name": "konto", "inhaltsart": "geschichten",
                                 "geschichten": {"sprecher": STIMME[INHALT], "quelle": "fiktion",
                                                 "suchbegriffe": ["x"]}})
    skript = {"hook": {"text": SATZ[INHALT], "bild": "x"}, "szenen": [{"text": SATZ[INHALT], "bild": "x"}] * 6,
              "frage": "?", "hashtags": ["#a"], "quelle_art": "fiktion"}
    caption = reels.geschichten_caption(cfg, skript)
    assert "KI" not in caption and "AI-generated" not in caption
    teile = reels.segmente(cfg, skript)
    assert "@konto" in teile[-1]["unterzeile"] and "Follow" not in teile[-1]["unterzeile"]
    assert "comments" not in teile[-1]["sprechen"]


def test_keine_bibelverse_in_anderen_sprachen():
    assert not bibel.VERFUEGBAR and not bibel.ist_stelle("Psalm 23,1")
    with pytest.raises(ValueError, match="Bible verses are not possible"):
        sprueche._pruefen({"text": "Der Herr ist mein Hirte", "stelle": "Psalm 23,1"}, zitat=True)


def test_wikipedia_in_der_inhaltssprache():
    assert geschichten.WIKI == INHALT
    assert geschichten._sprache(f"{INHALT}:Titel") == (INHALT, "Titel")
    assert geschichten._sprache("en:Title") == ("en", "Title")
