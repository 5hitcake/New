"""Prüft KI-Bilder mit einem Bild-verstehenden Modell (Cloudflare Workers AI, kostenlos), bevor sie gepostet werden.

Abgelehnt wird nur bei deutlichen Fehlern, die man sofort sieht:
- Schrift, Buchstaben, Wasserzeichen im Bild (KI-Schrift ist fast immer Kauderwelsch)
- verformte Körper: zusätzliche oder fehlende Gliedmaßen, Tiere mit falscher Beinzahl, verschmolzene Figuren,
  entstellte Gesichter, Hände mit zu vielen Fingern
- das Hauptmotiv der Szene fehlt
Ist kein Prüfmodell erreichbar, gilt das Bild als in Ordnung: die Prüfung ist ein Zusatz, kein Muss.
"""
import base64
import io
import json
import os
import re

import requests

from .sprache import t

MODELLE = [
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/mistralai/mistral-small-3.1-24b-instruct",
]
FRAGE = """You are a strict quality inspector for AI-generated images that will be posted on Instagram.
Intended scene: {szene}
Inspect the image slowly, figure by figure. Then answer ONLY with this JSON (compact, no comments; for groups and
crowds list only the 5 most prominent figures):
{{"tiere": [{{"art": "dog", "beine": 4}}],
  "personen": [{{"koepfe": 1, "gesicht_ok": true, "arme": 2, "beine": 2, "haende_ok": true}}],
  "koepfe_gesamt": 1, "koerper_gesamt": 1,
  "schwebt": false,
  "schrift": false,
  "motiv_da": true,
  "fehler": ["short description per clear defect"]}}
Rules for the fields:
- "tiere": every animal you see with the number of legs you can COUNT (count each visible leg and paw; if two
  animals overlap, count carefully which legs belong to which). Birds have 2 legs. Leave out legs that are
  hidden behind something.
- "personen": every person or creature with a human-like body: how many heads are attached to THIS body (look
  closely where two people stand close together: two heads growing out of one coat or one pair of shoulders
  means "koepfe": 2), is the face well-formed (not missing, blank,
  melted or monstrous unless the scene asks for it), how many arms and legs are attached, and are the visible
  hands normal (false only for clearly too many or fused fingers).
- "koepfe_gesamt" / "koerper_gesamt": count all human heads and all human bodies (torsos) in the image
  separately. Heads without their own torso are a defect.
- "schwebt": true only if a person or animal that should stand, walk or run clearly floats: its shadow is far
  away from its feet, or it hangs in the air with no contact to the ground, and the scene does not ask for
  jumping or flying. A runner with one foot just lifted is normal.
- "schrift": true if there is ANY text, letters, numbers, writing-like scribbles, signature, logo or watermark.
- "motiv_da": false only if the main subject of the intended scene is clearly missing.
- "fehler": list ONLY clear defects: deformed or merged bodies, two heads on one body, extra or missing limbs, impossible anatomy,
  an animal standing or acting like a human when the scene does not ask for it, objects melted into bodies.
Do NOT complain about setting details, colours, clothing, age, artistic style or missing small details."""

_tot = set()  # Modelle, die in diesem Lauf nicht antworten
_aussetzer = {}  # unlesbare Antworten hintereinander je Modell


def _jpeg_base64(bild, kante=640):
    klein = bild.convert("RGB").copy()
    klein.thumbnail((kante, kante))
    puffer = io.BytesIO()
    klein.save(puffer, "JPEG", quality=85)
    return base64.b64encode(puffer.getvalue()).decode()


def _antwort(daten):
    erg = daten.get("result") or {}
    aus = erg.get("response")
    if aus is None and erg.get("choices"):
        aus = erg["choices"][0]["message"]["content"]
    if isinstance(aus, (dict, list)):
        return aus
    return _json_lesen(str(aus or ""))


def _json_lesen(text):
    """Liest das JSON der Antwort, auch wenn das Modell Kommentare, Kommas zu viel oder einen abgeschnittenen
    Schluss liefert (passiert bei Bildern mit vielen Figuren). None, wenn nichts Brauchbares drinsteht."""
    start = text.find("{")
    if start < 0:
        return None
    roh = re.sub(r"//[^\n]*", "", text[start:])
    ende = roh.rfind("}")
    kandidaten = [roh[:ende + 1]] if ende >= 0 else []
    # abgeschnitten: hinter dem letzten vollständigen Eintrag schließen
    stapel, im_text, esc, letzte = [], False, False, None
    for i, z in enumerate(roh):
        if im_text:
            esc = (z == "\\") and not esc
            if z == '"' and not esc:
                im_text = False
            continue
        if z == '"':
            im_text = True
        elif z in "{[":
            stapel.append("}" if z == "{" else "]")
        elif z in "}]" and stapel:
            stapel.pop()
            letzte = (i, list(stapel))
    if letzte:
        i, rest = letzte
        kandidaten.append(roh[:i + 1] + "".join(reversed(rest)))
    for k in kandidaten:
        k = re.sub(r",\s*([}\]])", r"\1", k)
        try:
            daten = json.loads(k)
        except ValueError:
            continue
        if isinstance(daten, dict):
            return daten
    return None


def pruefen(bild, szene, http=requests):
    """(ok, fehler). ok=True auch dann, wenn nicht geprüft werden konnte."""
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token or os.environ.get("KIT_BILDPRUEFUNG") == "aus":
        return True, []
    inhalt = [{"type": "text", "text": FRAGE.format(szene=str(szene)[:400])},
              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg_base64(bild)}}]
    for modell in MODELLE:
        if modell in _tot:
            continue
        try:
            resp = http.post(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}",
                             headers={"Authorization": f"Bearer {token}"}, timeout=90,
                             json={"messages": [{"role": "user", "content": inhalt}], "max_tokens": 900,
                                   "temperature": 0.1})
            if not resp.ok:
                print(t("  Bildprüfung", "  Image check") + f" {modell.split('/')[-1]}: HTTP {resp.status_code}")
                if "daily free allocation" in resp.text:
                    _tot.update(MODELLE)  # Kontingent leer: heute nicht mehr prüfen, Bilder trotzdem nutzen
                    return True, []
                _tot.add(modell)
                continue
            daten = _antwort(resp.json())
            if not isinstance(daten, dict) or not ({"tiere", "personen", "fehler", "schrift"} & set(daten)):
                # eine unlesbare Antwort ist kein Grund, das Modell für den ganzen Lauf abzuschalten
                _aussetzer[modell] = _aussetzer.get(modell, 0) + 1
                print(t("  Bildprüfung", "  Image check") + f" {modell.split('/')[-1]}: "
                      + t("Antwort unlesbar", "unreadable answer"))
                if _aussetzer[modell] >= 3:
                    _tot.add(modell)
                continue
            _aussetzer[modell] = 0
            return auswerten(daten)
        except Exception as exc:  # noqa: BLE001 - nächstes Prüfmodell
            print(t("  Bildprüfung", "  Image check") + f" {modell.split('/')[-1]}: {type(exc).__name__}")
            _tot.add(modell)
    return True, []


# Freitext-Fehler zählen nur, wenn es echte Fehler sind. Die Modelle bemängeln sonst Nebensachen (Farbe eines
# Mantels, fehlende Details), und die Ersatzbilder sind aufgebraucht, bevor die wichtigen Szenen kommen.
ECHT = re.compile(r"upright|standing like a human|extra|missing (arm|leg|hand|head|face|paw)|deform|merged|melted|"
                  r"fused|distort|mutat|disfigur|text|letter|writing|watermark|signature|logo|too many|six fingers|"
                  r"three arms|three legs|two heads", re.I)
ZWEIBEINER = ("bird", "chicken", "hen", "rooster", "duck", "goose", "swan", "owl", "eagle", "hawk", "falcon", "raven",
              "crow", "parrot", "penguin", "pigeon", "dove", "ostrich", "flamingo", "heron", "stork", "seagull", "gull",
              "sparrow", "robin", "kangaroo", "dinosaur", "t-rex", "tyrannosaurus", "human", "person", "man", "woman",
              "child")
OHNE_BEINE = ("snake", "serpent", "fish", "whale", "dolphin", "shark", "worm", "eel", "octopus", "squid", "jellyfish",
              "snail", "slug", "seal", "insect", "spider", "ant", "bee", "butterfly", "beetle", "crab", "lobster",
              "scorpion", "centipede", "dragon", "mermaid", "statue")


def auswerten(daten):
    """(ok, fehler) aus der strukturierten Antwort: Beine zählen, Gesichter, Hände, Schrift, Motiv."""
    fehler = [str(x) for x in daten.get("fehler") or [] if ECHT.search(str(x))][:4]
    for tier in daten.get("tiere") or []:
        if not isinstance(tier, dict):
            continue
        art = str(tier.get("art", "")).lower()
        try:
            beine = int(tier.get("beine"))
        except (TypeError, ValueError):
            continue
        if any(w in art for w in OHNE_BEINE):
            continue
        soll = 2 if any(w in art for w in ZWEIBEINER) else 4
        if beine > soll:  # weniger sichtbare Beine sind meist nur verdeckt
            fehler.insert(0, f"{art or 'animal'} with {beine} legs")
    for person in daten.get("personen") or []:
        if not isinstance(person, dict):
            continue
        try:
            if int(person.get("koepfe", 1)) > 1:
                fehler.insert(0, "a person with two heads")
        except (TypeError, ValueError):
            pass
        if person.get("gesicht_ok") is False:
            fehler.insert(0, "a face is missing or deformed")
        if person.get("haende_ok") is False:
            fehler.insert(0, "deformed hands")
        for teil, soll in (("arme", 2), ("beine", 2)):
            try:
                n = int(person.get(teil))
            except (TypeError, ValueError):
                continue
            if n > soll:
                fehler.insert(0, f"a person with {n} {'arms' if teil == 'arme' else 'legs'}")
    try:
        if int(daten.get("koepfe_gesamt", 0)) > int(daten.get("koerper_gesamt", 99)) >= 1:
            fehler.insert(0, "more heads than bodies (a body with two heads)")
    except (TypeError, ValueError):
        pass
    if daten.get("schwebt"):
        fehler.insert(0, "a figure floats above the ground (shadow detached)")
    if daten.get("schrift"):
        fehler.insert(0, "text or writing in the image")
    if daten.get("motiv_da") is False:
        fehler.insert(0, "the main subject of the scene is missing")
    fehler = list(dict.fromkeys(fehler))
    return not fehler, fehler[:5]


def gepruefter_versuch(erzeugen, prompt, szene, budget, nr=0, ausgabe=print):
    """Bild erzeugen und prüfen. Bei deutlichen Fehlern neu erzeugen, höchstens 3 Versuche pro Bild und
    insgesamt so viele Ersatzbilder, wie budget["neu"] erlaubt. Sonst das Bild mit den wenigsten Fehlern.
    Gibt None zurück, wenn gar kein Bild erzeugt werden konnte."""
    bestes, bestes_n, fehler = None, 99, []
    for versuch in range(3):
        if versuch == 0:
            p = prompt
        else:  # beim neuen Versuch genau das vermeiden, was bemängelt wurde
            p = prompt + ", anatomically correct, natural proportions, clean simple composition"
            if any(re.search(r"text|letter|writ|watermark|signature|logo", f, re.I) for f in fehler):
                p += ", absolutely no signs, no books, no writing, no letters, no logos anywhere"
            if any(re.search(r"subject", f, re.I) for f in fehler):
                p = f"{szene}, clearly showing {szene.split(',')[0]}, " + p
        bild = erzeugen(p)
        if bild is None:
            return bestes
        ok, fehler = pruefen(bild, szene)
        if ok:
            if versuch:
                ausgabe(t(f"  Bild {nr + 1}: Versuch {versuch + 1} ok", f"  Image {nr + 1}: attempt {versuch + 1} ok"))
            return bild
        ausgabe(t(f"  Bild {nr + 1} verworfen: ", f"  Image {nr + 1} rejected: ") + "; ".join(fehler)[:200])
        if len(fehler) < bestes_n:
            bestes, bestes_n = bild, len(fehler)
        if budget["neu"] <= 0:
            break
        budget["neu"] -= 1
    return bestes
