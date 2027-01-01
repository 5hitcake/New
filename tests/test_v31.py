"""Tests für Version 3.1: Hashtag-Grenze, Bildprüfung, Lektorat, Aussprache, Musikwahl, Vorlauf."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from autopilot import __main__ as cli
from autopilot import aussprache, bildpruefung, geschichten, inhalte, lektorat, reel, reels
from autopilot.einstellungen import KitFehler, pruefen
from autopilot.sprache import falsche_sprache

BERLIN = ZoneInfo("Europe/Berlin")


def cfg_basis(**extra):
    roh = {"instagram_name": "testkonto", "inhaltsart": "zitate", "zeitplan": {
        "zeitzone": "Europe/Berlin",
        "bild": {"aktiv": True, "tage": ["mo", "di", "mi", "do", "fr", "sa", "so"], "uhrzeit": "18:00"},
        "reel": {"aktiv": False}, "story": {"aktiv": True}}}
    roh.update(extra)
    return pruefen(roh)


# ---------------------------------------------------------------- Hashtags

def test_hashtags_hoechstens_fuenf():
    text = inhalte.hashtags_begrenzen("Spruch\n\n#a #b #c #A #d #e #f #g")
    assert text == "Spruch\n\n#a #b #c #d #e"
    assert inhalte.hashtags_begrenzen("C&#39;est la vie #x") == "C&#39;est la vie #x"


def test_caption_mit_sieben_hashtags_in_den_einstellungen():
    cfg = cfg_basis(caption={"anzahl_hashtags": 9}, hashtags={"allgemein": [f"#t{i}" for i in range(10)]})
    assert cfg["anzahl_hashtags"] == 5
    caption = inhalte.caption_bauen(cfg, {"text": "Hallo", "autor": "", "kategorie": ""})
    assert caption.count("#") == 5


def test_reel_caption_hoechstens_fuenf_hashtags():
    cfg = cfg_basis(inhaltsart="geschichten", geschichten={"hashtags": ["#f1", "#f2", "#f3", "#f4"],
                                                           "quelle": "fiktion", "suchbegriffe": ["x"]})
    skript = {"hook": {"text": "Ein Satz."}, "frage": "Und du?", "hashtags": ["#s1", "#s2", "#s3"],
              "quelle_art": "fiktion"}
    tags = [w for w in reels.geschichten_caption(cfg, skript).split() if w.startswith("#")]
    assert tags == ["#s1", "#s2", "#f1", "#f2", "#f3"]


def test_instagram_bekommt_hoechstens_fuenf_hashtags(monkeypatch):
    from autopilot import instagram

    gesendet = {}

    class Antwort:
        ok = True

        def json(self):
            return {"id": "1"}

    def post(url, data=None, timeout=None):
        gesendet.update(data)
        return Antwort()

    monkeypatch.setattr(instagram.SITZUNG, "post", post)
    instagram._container("1", "EAA", {"typ": "bild", "caption": "x #1 #2 #3 #4 #5 #6"}, "https://u")
    assert gesendet["caption"].count("#") == 5


# ---------------------------------------------------------------- Bildprüfung

def test_bildpruefung_findet_echte_fehler():
    ok, fehler = bildpruefung.auswerten({"tiere": [{"art": "wolf", "beine": 5}], "personen": [], "schrift": False})
    assert not ok and "wolf with 5 legs" in fehler[0]
    ok, fehler = bildpruefung.auswerten({"tiere": [{"art": "raven", "beine": 2}, {"art": "dog", "beine": 3}],
                                         "personen": [{"gesicht_ok": True, "arme": 2, "beine": 2}],
                                         "schrift": False, "motiv_da": True, "fehler": ["the coat is red"]})
    assert ok and not fehler  # verdecktes Bein und Nebensachen sind kein Fehler
    ok, fehler = bildpruefung.auswerten({"schrift": True, "personen": [{"haende_ok": False}]})
    assert not ok and any("text" in f for f in fehler) and any("hands" in f for f in fehler)


def test_gepruefter_versuch_erzeugt_neu(monkeypatch):
    urteile = iter([(False, ["text or writing in the image"]), (True, [])])
    monkeypatch.setattr(bildpruefung, "pruefen", lambda bild, szene: next(urteile))
    prompts = []

    def erzeugen(prompt):
        prompts.append(prompt)
        return Image.new("RGB", (8, 8))

    budget = {"neu": 3}
    bild = bildpruefung.gepruefter_versuch(erzeugen, "a cat", "a cat", budget, ausgabe=lambda x: None)
    assert bild is not None and len(prompts) == 2 and budget["neu"] == 2
    assert "no writing" in prompts[1]


def test_gepruefter_versuch_respektiert_budget(monkeypatch):
    monkeypatch.setattr(bildpruefung, "pruefen", lambda bild, szene: (False, ["deformed hands"]))
    zaehler = []
    bild = bildpruefung.gepruefter_versuch(lambda p: zaehler.append(p) or Image.new("RGB", (8, 8)), "x", "x",
                                           {"neu": 0}, ausgabe=lambda x: None)
    assert bild is not None and len(zaehler) == 1  # kein Ersatz mehr: das beste vorhandene Bild


def test_bildpruefung_ohne_cloudflare_laesst_durch(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    assert bildpruefung.pruefen(Image.new("RGB", (8, 8)), "x") == (True, [])


# ---------------------------------------------------------------- Lektorat

SKRIPT = {
    "titel": "Mary Celeste",
    "hook": {"text": "Das Schiff war völlig intakt, doch niemand war an Bord.", "bild": "empty ship"},
    "szenen": [{"text": f"Im Jahr 1872 fand eine Mannschaft die Brigg führerlos auf dem "
                        f"{'*Atlantik*' if i == 0 else 'Atlantik'} treibend {i}.",
                "bild": "ship in fog"} for i in range(6)],
    "frage": "Meuterei auf dem Atlantik oder ein Unglück?",
    "hashtags": ["#rätsel"],
}


class Woerterbuch:
    def lookup(self, wort):
        return wort.lower() not in ("viciouso", "treibund")


def test_falsche_woerter():
    assert lektorat.falsche_woerter(["Der viciouso Wolf rennt", "Odin lacht"], d=Woerterbuch()) == ["viciouso"]


def test_lektorat_uebernimmt_bessere_fassung(monkeypatch):
    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: Woerterbuch())
    besser = json.loads(json.dumps(SKRIPT))
    besser["hook"]["text"] = "Die Tische waren gedeckt, aber die ganze Mannschaft war spurlos verschwunden."
    besser["szenen"][1]["text"] = "Doch kurz darauf entdeckten Seeleute, dass das Rettungsboot fehlte, ganz *spurlos*."
    besser["szenen"][1]["bild"] = "SOLL NICHT ÜBERNOMMEN WERDEN"
    aufrufe = []

    def chat(nachrichten, modell):
        aufrufe.append(nachrichten[0]["content"])
        return json.dumps(besser) if len(aufrufe) == 1 else json.dumps({"falsch": [], "gruende": []})

    neu = lektorat.lektorieren(json.loads(json.dumps(SKRIPT)), chat, "m", quelltext="Quelle", ausgabe=lambda x: None)
    assert neu["hook"]["text"] == besser["hook"]["text"]
    assert neu["szenen"][1]["text"] == besser["szenen"][1]["text"]
    assert neu["szenen"][1]["bild"] == "ship in fog"  # Bildbeschreibungen bleiben
    assert "Lektor" in aufrufe[0] and len(aufrufe) == 2  # Lektorat + Faktencheck


def test_lektorat_setzt_verfaelschte_szene_zurueck(monkeypatch):
    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: None)
    falsch = json.loads(json.dumps(SKRIPT))
    falsch["szenen"][2]["text"] = "Im Jahr 1900 fand eine Mannschaft die Brigg führerlos auf dem Atlantik treibend."
    antworten = iter([json.dumps(falsch), json.dumps({"falsch": [3], "gruende": ["Jahr falsch"]})])
    neu = lektorat.lektorieren(json.loads(json.dumps(SKRIPT)), lambda n, m: next(antworten), "m",
                               quelltext="Quelle", ausgabe=lambda x: None)
    assert neu["szenen"][2]["text"] == SKRIPT["szenen"][2]["text"]


def test_lektorat_verwirft_kaputte_antwort(monkeypatch):
    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: None)
    kaputt = json.loads(json.dumps(SKRIPT))
    kaputt["szenen"] = kaputt["szenen"][:3]
    for antwort in (json.dumps(kaputt), "kein json"):
        neu = lektorat.lektorieren(json.loads(json.dumps(SKRIPT)), lambda n, m, a=antwort: a, "m",
                                   ausgabe=lambda x: None)
        assert neu == SKRIPT


def test_skript_schreiben_mit_lektorat(monkeypatch):
    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: None)
    aufrufe = []

    def chat(nachrichten, modell):
        aufrufe.append(nachrichten[0]["content"][:40])
        return json.dumps(dict(SKRIPT, geeignet=True))

    g = {"thema": "Rätsel", "text_ki": "cloudflare", "szenen": 6}
    skript, grund = geschichten.skript_schreiben(g, "", "Erfinde etwas", chat, quelle="fiktion")
    assert skript and not grund and len(aufrufe) == 2 and "Lektor" in aufrufe[1]
    aufrufe.clear()
    skript, _ = geschichten.skript_schreiben(dict(g, lektorat=False), "", "Erfinde etwas", chat, quelle="fiktion")
    assert skript and len(aufrufe) == 1


# ---------------------------------------------------------------- Aussprache

def test_aussprache(tmp_path):
    datei = tmp_path / "aussprache.txt"
    datei.write_text("# Erklärung\nTyr = Tür\nNew York = Nju Jork\nkaputt\n", encoding="utf-8")
    liste = aussprache.laden(str(datei))
    assert liste == {"Tyr": "Tür", "New York": "Nju Jork"}
    assert aussprache.anwenden("Tyr verlor in New York seine Hand. Tyrannen nicht.", liste) == \
        "Tür verlor in Nju Jork seine Hand. Tyrannen nicht."


def test_aussprache_nur_im_gesprochenen_text(monkeypatch):
    monkeypatch.setattr(aussprache, "laden", lambda pfad=None: {"Tyr": "Tür"})
    gesprochen = []

    class Stimme:
        def sprechen(self, text, ziel):
            gesprochen.append(text)
            return 1.0

    teile = [{"text": "Tyr opferte seine *Hand*."}]
    reels._sprechen(teile, Stimme(), "/tmp")
    assert gesprochen == ["Tür opferte seine *Hand*."] and teile[0]["text"].startswith("Tyr")


# ---------------------------------------------------------------- Musik

def test_musik_fest_gewaehlt(tmp_path, monkeypatch):
    musik = tmp_path / "musik"
    (musik / "duester").mkdir(parents=True)
    for name in ("b.mp3", "a.mp3", "duester/d.mp3"):
        (musik / name).write_bytes(b"x")
    monkeypatch.setattr(reel, "MUSIK", str(musik))
    assert reel.musik_waehlen(wahl="aus") is None
    assert reel.musik_waehlen(wahl="b.mp3").endswith("b.mp3")
    verlauf = {}
    reihe = [reel.musik_waehlen(wahl="wechseln", verlauf=verlauf) for _ in range(4)]
    assert [r.split("musik/")[1] for r in reihe] == ["a.mp3", "b.mp3", "duester/d.mp3", "a.mp3"]
    assert reel.musik_waehlen(wahl="stimmung", stimmung="duester").endswith("d.mp3")
    assert reel.musik_waehlen(wahl="stimmung", stimmung="ruhig").endswith("a.mp3")  # kein Ordner: musik selbst


def test_musikwahl_wird_geprueft(tmp_path, monkeypatch):
    from autopilot import einstellungen

    monkeypatch.setattr(einstellungen, "MUSIK", str(tmp_path))
    (tmp_path / "lied.mp3").write_bytes(b"x")
    assert cfg_basis(reel={"musik": "lied.mp3"})["musik"] == "lied.mp3"
    assert cfg_basis(reel={"musik": "off"})["musik"] == "aus"
    assert cfg_basis(reel={"musik": "rotate"})["musik"] == "wechseln"
    with pytest.raises(KitFehler, match="lied.mp3"):
        cfg_basis(reel={"musik": "fehlt.mp3"})


# ---------------------------------------------------------------- Vorlauf

def test_bald_faellig():
    cfg = cfg_basis()
    verlauf = {"zuletzt": {}}
    frueh = datetime(2026, 12, 22, 12, 20, tzinfo=BERLIN)
    assert inhalte.bald_faellig(cfg, verlauf, frueh) == []
    vorher = datetime(2026, 12, 22, 15, 20, tzinfo=BERLIN)
    assert inhalte.bald_faellig(cfg, verlauf, vorher) == ["bild", "story"]
    verlauf["vorrat"] = {"bild": {"datum": "2026-12-22"}, "story": {"datum": "2026-12-22"}}
    assert inhalte.bald_faellig(cfg, verlauf, vorher) == []
    verlauf["vorrat"] = {"bild": {"datum": "2026-12-21"}}  # von gestern zählt nicht
    assert inhalte.bald_faellig(cfg, verlauf, vorher) == ["bild", "story"]
    assert inhalte.bald_faellig(cfg, {"zuletzt": {}}, datetime(2026, 12, 22, 18, 20, tzinfo=BERLIN)) == []


def test_vorlauf_erstellt_vorher_und_postet_puenktlich(tmp_path, monkeypatch):
    from autopilot import einstellungen

    verlauf_datei = tmp_path / "verlauf.json"
    monkeypatch.setattr(inhalte, "VERLAUF", str(verlauf_datei))
    monkeypatch.setattr(inhalte, "verlauf_laden", lambda pfad=str(verlauf_datei): (
        json.loads(verlauf_datei.read_text()) if verlauf_datei.exists() else
        {"benutzt": {"bild": [], "reel": []}, "zuletzt": {}, "heute_bild": {}, "token_erneuert": None}))
    monkeypatch.setattr(inhalte, "verlauf_speichern", lambda d, pfad=None: verlauf_datei.write_text(json.dumps(d)))
    monkeypatch.setattr(cli, "AUSGABE", str(tmp_path / "ausgabe"))
    monkeypatch.setattr(cli, "verlauf_sichern", lambda: None)
    monkeypatch.setattr(cli, "laden", lambda: cfg_basis())
    monkeypatch.setenv("IG_ACCESS_TOKEN", "EAAx")
    erstellt, gepostet, bereit = [], [], []

    def erstellen(cfg, typ, verlauf=None, *a, **k):
        erstellt.append(typ)
        return {"typ": typ, "datei": f"ausgabe/{typ}.jpg", "text": f"Text {typ}", "caption": ""}

    def posten(cfg, typ):
        gepostet.append((typ, cli._lesen(typ)["text"]))
        v = inhalte.verlauf_laden()
        v["zuletzt"][typ] = "2026-12-22"
        inhalte.verlauf_speichern(v)

    monkeypatch.setattr(cli, "erstellen", erstellen)
    monkeypatch.setattr(cli, "posten", posten)
    uhr = {"jetzt": datetime(2026, 12, 22, 15, 20, tzinfo=BERLIN)}
    monkeypatch.setattr(cli, "_jetzt", lambda cfg: uhr["jetzt"])
    monkeypatch.setattr(inhalte, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: uhr["jetzt"])}))

    assert cli.lauf("automatisch", bereitstellen=lambda: bereit.append(1)) == 0
    assert erstellt == ["bild", "story"] and not gepostet and bereit == [1]
    gespeichert = json.loads(verlauf_datei.read_text())
    assert set(gespeichert["vorrat"]) == {"bild", "story"}

    uhr["jetzt"] = datetime(2026, 12, 22, 16, 20, tzinfo=BERLIN)  # nächster Lauf: nichts Neues
    assert cli.lauf("automatisch", bereitstellen=lambda: bereit.append(2)) == 0
    assert erstellt == ["bild", "story"] and not gepostet

    uhr["jetzt"] = datetime(2026, 12, 22, 18, 20, tzinfo=BERLIN)  # Postzeit: nur veröffentlichen
    assert cli.lauf("automatisch", bereitstellen=lambda: bereit.append(3)) == 0
    assert erstellt == ["bild", "story"]
    assert gepostet == [("bild", "Text bild"), ("story", "Text story")]
    assert 3 not in bereit  # Dateien liegen schon im Branch media
    assert json.loads(verlauf_datei.read_text()).get("vorrat") == {}


def test_vorlauf_fehler_macht_keinen_roten_lauf(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_zusammenfassung", lambda x: None)
    monkeypatch.setattr(cli, "mit_profil", lambda cfg, v: cfg)

    def erstellen(*a, **k):
        raise KitFehler("Kontingent leer")

    monkeypatch.setattr(cli, "erstellen", erstellen)
    monkeypatch.setattr(cli, "_jetzt", lambda cfg: datetime(2026, 12, 22, 15, 20, tzinfo=BERLIN))
    assert cli.vorrat_erstellen(cfg_basis(), {}, ["bild", "story"], lambda: None) == 0


# ---------------------------------------------------------------- Sprache

def test_falsche_sprache_deutsch():
    assert falsche_sprache("The ship was found and the crew was gone.")
    assert not falsche_sprache("Das Schiff trieb führerlos über den Atlantik.")


def test_titel_passt_streng():
    assert geschichten._titel_passt("Delfine", "Delfine")
    assert geschichten._titel_passt("Delfine (Gattung)", "Delfine")
    assert not geschichten._titel_passt("Wal- und Delfinschutz-Forum", "Delfin")
    assert geschichten._titel_passt("Tyrannosaurus rex", "Tyrannosaurus")


def test_bildbeschreibungen_englisch_und_ohne_schrift():
    skript = {"hook": {"text": "x", "bild": "Gruppe von Menschen mit Plakaten am Strand"},
              "szenen": [{"text": "x", "bild": "a dolphin jumping at sunset"},
                         {"text": "x", "bild": "a closed dolphinarium with a sign on the door"}]}
    probleme = geschichten.bild_probleme(skript)
    assert len(probleme) == 2 and "English" in probleme[0] or "Englisch" in probleme[0]
    assert "sign" in probleme[1]


# ---------------------------------------------------------------- Auftrag des Nutzers

def test_anweisungen_themenneutral():
    from autopilot import sprueche

    system = geschichten.system_prompt("Kochen", "nacherzaehlung", 6, "Italienische Familienrezepte und ihre Geschichten")
    assert "Italienische Familienrezepte" in system and "verbindlich" in system
    for wort in ("Bibel", "Grimm", "Geister", "Tyrannosaurus"):
        assert wort not in system
    assert sprueche.bibel_regel("Kochrezepte für Studenten") == ""
    assert "Bibel" in sprueche.bibel_regel("Tägliche Bibelverse und Glaube")
    assert geschichten.glaubensthema("Christliche Impulse") and not geschichten.glaubensthema("Kochen")


def test_auftragscheck_laesst_neu_schreiben_und_lehnt_ab(monkeypatch):
    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: None)
    skript = dict(SKRIPT, geeignet=True)
    antworten = []

    def chat(nachrichten, modell):
        system = nachrichten[0]["content"]
        antworten.append(system[:30])
        if "erfüllt" in system or "Auftrag eines Nutzers" in system:
            return json.dumps({"passt": False, "grund": "Thema verfehlt"})
        return json.dumps(skript)

    g = {"thema": "Kochen", "text_ki": "cloudflare", "szenen": 6, "beschreibung": "Kochrezepte", "lektorat": False}
    ergebnis, grund = geschichten.skript_schreiben(g, "", "Erfinde etwas", chat, quelle="fiktion")
    assert ergebnis is None and grund.startswith(geschichten.PASST_NICHT) and "Thema verfehlt" in grund
    assert sum("Auftrag eines Nutzers" in a or "prüfst, ob" in a for a in antworten) == 2  # einmal neu geschrieben


def test_titelsuche_nimmt_die_besten_treffer(monkeypatch):
    gesehen = []
    monkeypatch.setattr(geschichten, "_wiki", lambda params, lang, http: gesehen.append(params) or {})
    geschichten.suchen("El enigma de las líneas de Nazca", beste=True)
    assert gesehen[-1]["sroffset"] == 0


def test_denkende_modelle_bekommen_mehr_platz():
    assert geschichten._denkt("@cf/zai-org/glm-4.7-flash") and geschichten._denkt("@cf/google/gemma-4-26b-a4b-it")
    assert not geschichten._denkt("@cf/meta/llama-3.3-70b-instruct-fp8-fast")


def test_testlauf_es_2_korrekturen():
    from autopilot import geschichten as g
    from autopilot.bildpruefung import _json_lesen
    from autopilot.sprache import nicht_englisch

    assert nicht_englisch("Barcos franceses llegando a la costa de Saint-Domingue")
    assert not nicht_englisch("Día de los Muertos altar with candles and marigolds")
    assert g._halbe_frage("¿Fracasó por?") and not g._halbe_frage("What would you have done?")
    assert not g._titel_passt("Expedición francesa de Saint-Domingue", "La expedición de la Joyeuse")
    assert _json_lesen('{"personen": [{"arme": 2}, {"arme": 2, "bei') == {"personen": [{"arme": 2}]}
    assert _json_lesen('{"schrift": false, "fehler": [],}') == {"schrift": False, "fehler": []}


def test_testlauf_es_3_korrekturen():
    from autopilot import geschichten as g

    assert g._personenname("Portrait of Charles C. Taylor in his uniform", "El teniente Charles C. Taylor") == \
        "Charles C. Taylor"
    assert g._personenname("Five planes over the ocean, 1945", "El vuelo 19") is None


def test_testlauf_de_2_korrekturen():
    from autopilot import geschichten as g

    assert g.BILD_NAHAUFNAHME.search("Close-up of a dolphin's mouth making a whistle sound")
    assert not g.BILD_NAHAUFNAHME.search("Two dolphins swimming side by side in clear water")


def test_testlauf_it_korrekturen():
    from autopilot import geschichten as g

    assert g._titel_passt("Miracolo di san Gennaro", "La leggenda di San Gennaro e il miracolo del sangue")
    assert not g._titel_passt("Napoli", "La leggenda di San Gennaro")
    assert not g._titel_passt("Expedición francesa de Saint-Domingue", "La expedición de la Joyeuse")
    assert not g.reisethema("Misteri e leggende d'Italia: storie vere") and g.reisethema("Reisetipps für Städtetrips")
    s = {"hook": {"text": "Il sangue si liquefa."},
         "szenen": [{"text": f"Il *sangue* {i}."} for i in range(4)] + [{"text": "Fine."}]}
    assert g._wiederholt([s["hook"]["text"]] + [x["text"] for x in s["szenen"]]) == "sangue"


def test_zwei_koepfe_werden_erkannt():
    from autopilot.bildpruefung import auswerten

    assert not auswerten({"personen": [{"koepfe": 2}], "fehler": []})[0]
    assert not auswerten({"personen": [{}], "koepfe_gesamt": 5, "koerper_gesamt": 4, "fehler": []})[0]
    assert auswerten({"personen": [{"koepfe": 1}], "koepfe_gesamt": 4, "koerper_gesamt": 4, "fehler": []})[0]


def test_lektorat_wiederholt_bei_kaputtem_json():
    from autopilot import lektorat

    aufrufe = []

    def chat(nachrichten, modell):
        aufrufe.append(nachrichten)
        return "Hier ist das Skript: {kaputt" if len(aufrufe) == 1 else "{}"

    lektorat.lektorieren({"hook": {"text": "Ein Hook."}, "szenen": [{"text": "Satz eins.", "bild": "x"}],
                          "frage": "Was denkst du?"}, chat, "m", ausgabe=lambda *_: None)
    assert len(aufrufe) == 2 and "JSON" in aufrufe[1][-1]["content"]
