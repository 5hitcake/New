"""Reels für die Inhaltsarten "geschichten" (KI-Story-Reel) und "eigene_medien" (eigene Fotos/Videos)."""
import os
import random
import re
import shutil
import tempfile

from PIL import Image

from . import aussprache, bildpruefung, design, ki_bilder, video
from .einstellungen import MEDIEN
from .sprache import c, t

BILDENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".heic")

try:  # iPhone-Fotos (HEIC) lesen können
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass
MAX_HASHTAGS = 5  # Instagram erlaubt seit Dezember 2025 höchstens 5 Hashtags pro Post
PAUSE = 0.35  # kurze Pause nach jedem gesprochenen Satz


def lesezeit(text):
    return max(2.5, len(text.replace("*", "").split()) / 2.6 + 1.0)


def _titelbild(hintergrund_png, text_ebene, ziel):
    basis = Image.open(hintergrund_png).convert("RGBA")
    Image.alpha_composite(basis, text_ebene).convert("RGB").save(ziel, "JPEG", quality=90)
    return ziel


# ---------------------------------------------------------------- Story-Reel

def segmente(cfg, skript):
    name = cfg["name_im_bild"] or f"@{cfg['instagram_name']}"
    abschluss = str((cfg.get("geschichten") or {}).get("abschluss") or "").strip()
    teile = [{"text": skript["hook"]["text"], "bild": 0, "gross": True}]
    teile += [{"text": s["text"], "bild": i + 1, "gross": False} for i, s in enumerate(skript["szenen"])]
    gesprochen = skript["frage"].replace("*", "") + c(" Schreib es in die Kommentare.", " Tell me in the comments.")
    if abschluss:  # eigener Schlusssatz, z.B. "Folge uns für mehr Geschichten aus dem Norden": wird auch gesprochen
        gesprochen += " " + abschluss.rstrip(".!") + "."
    teile.append({"text": skript["frage"], "bild": 0, "gross": True,
                  "unterzeile": abschluss or c("Folge {name} für mehr", "Follow {name} for more", name=name),
                  "sprechen": gesprochen})
    return teile


def eigene_fotos():
    """Nur Fotos (keine Videos) aus dem Ordner medien."""
    return [os.path.join(MEDIEN, f) for f in eigene_medien_liste() if f.lower().endswith(BILDENDUNGEN)]


def _bildquelle(wahl, zufall=random, ki=None):
    """Bilder für Sprecher-Reels: "ki", "eigene" (Fotos aus medien) oder "gemischt" (abwechselnd).
    ki: Funktion für KI-Bilder (Standard: ki_bilder.erzeugen, im Reel mit Bildprüfung)."""
    ki = ki or ki_bilder.erzeugen
    if wahl == "ki":
        return ki
    fotos = eigene_fotos()
    if not fotos:
        print(t("Hinweis: geschichten → bilder will eigene Fotos, aber im Ordner medien liegen keine. Nehme KI-Bilder.",
                "Note: stories → images wants your own photos, but the media folder has none. Using AI images."))
        return ki
    zufall.shuffle(fotos)
    zaehler = {"n": 0}

    def quelle(prompt):
        from PIL import Image, ImageOps

        i = zaehler["n"]
        zaehler["n"] += 1
        if wahl == "gemischt" and i % 2 == 1:
            return ki(prompt)
        with Image.open(fotos[i % len(fotos)]) as bild:
            return ImageOps.exif_transpose(bild).convert("RGB")

    return quelle


def _sprechen(teile, sprecher, arbeit):
    stimmen, dauern = [], []
    for i, teil in enumerate(teile):
        if sprecher:
            wav = os.path.join(arbeit, f"stimme_{i}.wav")
            d = sprecher.sprechen(aussprache.anwenden(teil.get("sprechen", teil["text"])), wav) + PAUSE
            stimmen.append(wav)
        else:
            d = lesezeit(teil["text"])
            stimmen.append(None)
        dauern.append(round(max(2.0, d), 2))
    return stimmen, dauern


def sprechen_mit_ersatz(teile, sprecher, arbeit):
    """Fällt die Online-Stimme mitten im Reel aus, spricht die Offline-Stimme das ganze Reel."""
    try:
        return _sprechen(teile, sprecher, arbeit)
    except Exception as exc:
        from . import sprecher as sprecher_modul

        if not isinstance(sprecher, sprecher_modul.EdgeSprecher):
            raise
        print(t(f"Online-Stimme ausgefallen ({type(exc).__name__}), nehme die Offline-Stimme.",
                f"Online voice failed ({type(exc).__name__}), using the offline voice."))
        return _sprechen(teile, sprecher_modul.ersatz(sprecher.tempo, sprecher.stimmung), arbeit)


def geschichten_reel(cfg, skript, ziel, musik=None, sprecher=None, bild_quelle=None, zufall=random):
    """Baut das Reel. Gibt (dauer, titelbild_jpg, bildquellen) zurück."""
    g = cfg["geschichten"]
    prompts = [skript["hook"]["bild"]] + [s["bild"] for s in skript["szenen"]]
    # Jedes KI-Bild wird geprüft (bildpruefung.py). Ersatzbilder: höchstens so viele, wie das Reel Bilder hat,
    # damit das kostenlose Tageskontingent für den Rest reicht.
    budget, szene = {"neu": len(prompts)}, {"text": "", "nr": 0}

    def ki_geprueft(prompt):
        return bildpruefung.gepruefter_versuch(ki_bilder.erzeugen, prompt, szene["text"], budget, szene["nr"])

    bild_quelle = bild_quelle or _bildquelle(g.get("bilder", "ki"), zufall, ki=ki_geprueft)
    video.ffmpeg_bereit()
    arbeit = tempfile.mkdtemp(prefix="reel_")
    try:
        bilder, quellen = [], []
        for i, prompt in enumerate(prompts):
            szene.update(text=prompt, nr=i)
            bild = bild_quelle(f"{prompt}, {g['bildstil'] or 'cinematic painting, dramatic light'}, vertical 9:16, no text")
            if bild is None:
                bild = design.hintergrund(cfg, f"verlauf:{zufall.randrange(len(cfg['farbverlaeufe']))}", design.HOCH)
                quellen.append("farbverlauf")
            else:
                quellen.append("ki")
            bilder.append(design.ki_bild_vorbereiten(bild, os.path.join(arbeit, f"bild_{i}.png")))

        teile = segmente(cfg, skript)
        stimmen, dauern = sprechen_mit_ersatz(teile, sprecher, arbeit)

        clips, titelbild = [], None
        for i, teil in enumerate(teile):
            ebene = design.untertitel_ebene(teil["text"], g["akzentfarbe"], teil["gross"], teil.get("unterzeile", ""),
                                            cfg["textfarbe"])
            ebene_png = os.path.join(arbeit, f"text_{i}.png")
            ebene.save(ebene_png)
            if i == 0:
                titelbild = _titelbild(bilder[0], ebene, os.path.splitext(ziel)[0] + "_titel.jpg")
            letzter = i == len(teile) - 1
            dauer = dauern[i] + (0 if letzter else video.UEBERBLENDUNG)
            c = os.path.join(arbeit, f"clip_{i}.mp4")
            video.clip(bilder[teil["bild"]], dauer, c, ebene_png, zoom_rein=i % 2 == 0)
            clips.append(c)

        stumm = os.path.join(arbeit, "stumm.mp4")
        video.zusammenfuegen(clips, dauern, stumm)
        stimme = None
        if quellen.count("farbverlauf") > max(1, len(quellen) // 3):
            # Lieber nicht posten als ein Reel voller leerer Farbflächen (z.B. Bild-KI-Kontingent leer)
            from .einstellungen import KitFehler

            raise KitFehler(t(f"{quellen.count('farbverlauf')} von {len(quellen)} Bildern konnten nicht erzeugt "
                              "werden (meist ist das Tageskontingent der Bild-KI aufgebraucht). Das Reel wird nicht "
                              "gepostet, der nächste Lauf versucht es erneut.",
                              f"{quellen.count('farbverlauf')} of {len(quellen)} images could not be created (usually "
                              "the image AI's daily allowance is used up). The Reel is not posted, the next run "
                              "tries again."))
        if sprecher:
            stimme = os.path.join(arbeit, "stimme.wav")
            video.tonspur(stimmen, dauern, stimme)
        gesamt = sum(dauern)
        video.fertigstellen(stumm, ziel, gesamt, stimme, musik, cfg["musik_lautstaerke"])
        return round(gesamt, 1), titelbild, quellen
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)


HERKUNFT = {
    "eigene_quellen": c("Quelle: {quelle}. Bilder KI-generiert.", "Source: {quelle}. Images AI-generated."),
    "wissen": c("Bilder KI-generiert.", "Images AI-generated."),
    "nacherzaehlung": c("Nacherzählt nach {quelle}. Bilder KI-generiert.", "Retold from {quelle}. Images AI-generated."),
    "wikipedia": c("Quelle: Wikipedia ({titel}). Bilder KI-generiert.", "Source: Wikipedia ({titel}). Images AI-generated."),
    "fiktion": c("Fiktive Geschichte, frei erfunden. Bilder KI-generiert.", "Fictional story, made up. Images AI-generated."),
    "eigene_texte": c("Bilder KI-generiert.", "Images AI-generated."),
}
KI_BILDER = c("Bilder KI-generiert.", "Images AI-generated.")


def _herkunft(skript):
    art = skript.get("quelle_art", "wikipedia")
    if art == "nacherzaehlung":
        q = skript.get("quelle") or ""
        if skript.get("quelle_projekt") == "wikipedia" and skript.get("quelle_artikel"):
            herkunft = f"{q}, " if q and q.lower() not in skript.get("titel", "").lower() else ""
            return c("Nacherzählt ({herkunft}Inhalt nach Wikipedia: {artikel}). ",
                     "Retold ({herkunft}plot from Wikipedia: {artikel}). ", herkunft=herkunft,
                     artikel=skript["quelle_artikel"]) + KI_BILDER
        if skript.get("quelle_projekt") == "wikisource":
            zusatz = q if q and q.lower() not in skript.get("titel", "").lower() else skript.get("titel", "")
            return HERKUNFT["nacherzaehlung"].format(quelle=f"{zusatz} ({c('Originaltext', 'original text')}: Wikisource)")
        if q and q.lower() not in skript.get("titel", "").lower():
            from . import bibel
            q = f"{q} ({bibel.UEBERSETZUNG})" if bibel.ist_stelle(q) else q
            return HERKUNFT["nacherzaehlung"].format(quelle=q)
        return c("Nacherzählt nach der Überlieferung. ", "Retold from tradition. ") + KI_BILDER
    if art == "wissen" and skript.get("quelle"):
        if skript.get("quelle_projekt") == "wikivoyage":
            return f"{c('Infos', 'Info')}: Wikivoyage ({skript['quelle']}). " + KI_BILDER
        return f"{c('Fakten', 'Facts')}: Wikipedia ({skript['quelle']}). " + KI_BILDER
    return HERKUNFT.get(art, "").format(titel=skript.get("titel", ""), quelle=skript.get("quelle", ""))


def geschichten_caption(cfg, skript, zufall=random):
    hook = skript["hook"]["text"].replace("*", "")
    # erst die passenden zur Geschichte, dann die festen, zusammen höchstens 5
    tags = list(dict.fromkeys(skript.get("hashtags", [])[:2] + cfg["geschichten"]["hashtags"]
                              + skript.get("hashtags", [])[2:]))[:MAX_HASHTAGS]
    teile = [hook, "", skript["frage"].replace("*", "") + " 👇", "",
             _herkunft(skript),
             "", " ".join(tags)]
    return "\n".join(teile).strip()[:2200]


# ---------------------------------------------------------------- Reel aus eigenen Fotos/Videos

def eigene_medien_liste():
    if not os.path.isdir(MEDIEN):
        return []
    endungen = BILDENDUNGEN + video.VIDEOENDUNGEN
    return sorted(f for f in os.listdir(MEDIEN) if f.lower().endswith(endungen) and not f.startswith("."))


def medien_waehlen(cfg, verlauf, zufall=random):
    """N unbenutzte Dateien; sind nicht genug übrig, beginnt eine neue Runde."""
    alle = eigene_medien_liste()
    n = cfg["eigene_medien"]["pro_reel"]
    benutzt = [m for m in verlauf.get("medien_benutzt", []) if m in alle]
    frei = [m for m in alle if m not in benutzt]
    if len(frei) >= n:
        wahl = zufall.sample(frei, n)
    else:  # Rest der Runde plus die am längsten nicht genutzten
        wahl = frei + benutzt[: n - len(frei)]
    return sorted(wahl, key=alle.index)


def _foto_vorbereiten(pfad, ziel):
    """Handy-Fotos richtig drehen (EXIF) und als PNG speichern, damit ffmpeg sie sicher liest."""
    from PIL import ImageOps

    ImageOps.exif_transpose(Image.open(pfad)).convert("RGB").save(ziel, "PNG")
    return ziel


def medien_reel(cfg, dateien, ziel, eintrag=None, musik=None):
    """Clips aus eigenen Fotos/Videos mit Überblendung, optional ein Spruch darüber."""
    m = cfg["eigene_medien"]
    video.ffmpeg_bereit()
    arbeit = tempfile.mkdtemp(prefix="medien_")
    try:
        ebene_png, titel_ebene = None, None
        if eintrag and m["text_einblenden"]:
            titel_ebene = design.untertitel_ebene(eintrag["text"], "#FFFFFF", True,
                                                  cfg["name_im_bild"], cfg["textfarbe"])
            ebene_png = os.path.join(arbeit, "text.png")
            titel_ebene.save(ebene_png)
        dauern = [m["sekunden_pro_clip"]] * len(dateien)
        clips = []
        quellen = []
        for i, datei in enumerate(dateien):
            pfad = os.path.join(MEDIEN, datei)
            if not video.ist_video(pfad):
                pfad = _foto_vorbereiten(pfad, os.path.join(arbeit, f"foto_{i}.png"))
            quellen.append(pfad)
            letzter = i == len(dateien) - 1
            c = os.path.join(arbeit, f"clip_{i}.mp4")
            video.clip(pfad, dauern[i] + (0 if letzter else video.UEBERBLENDUNG), c, ebene_png, zoom_rein=i % 2 == 0)
            clips.append(c)
        stumm = os.path.join(arbeit, "stumm.mp4")
        video.zusammenfuegen(clips, dauern, stumm)
        gesamt = sum(dauern)
        video.fertigstellen(stumm, ziel, gesamt, None, musik, cfg["musik_lautstaerke"])

        # Titelbild: erstes Foto (bzw. erstes Bild aus dem ersten Video) mit Text
        titel_png = os.path.join(arbeit, "titel.png")
        erstes = quellen[0]
        if video.ist_video(erstes):
            video._ff(["-i", erstes, "-frames:v", "1", os.path.join(arbeit, "frame.png")])
            erstes = os.path.join(arbeit, "frame.png")
        design._cover(Image.open(erstes).convert("RGB"), design.HOCH).save(titel_png)
        ebene = titel_ebene or Image.new("RGBA", design.HOCH, (0, 0, 0, 0))
        titelbild = _titelbild(titel_png, ebene, os.path.splitext(ziel)[0] + "_titel.jpg")
        return round(gesamt, 1), titelbild
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)


def text_ohne_markierung(text):
    return re.sub(r"\*", "", text)
