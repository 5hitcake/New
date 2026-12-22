"""Sprecher-Stimme.

Die natürlichen Stimmen (STIMMKATALOG unten) sind Microsoft-Neural-Stimmen über edge-tts: kostenlos, ohne Konto,
brauchen Internet. Welche es gibt, hängt von der Inhaltssprache ab. Fällt die Online-Stimme aus, spricht
automatisch eine Offline-Stimme (Piper) derselben Sprache.
Deutsch zusätzlich offline: Thorsten (Thorsten-Voice, CC0: frei, auch kommerziell) und "karlsson"
(M-AILABS, Lizenz vor kommerzieller Nutzung selbst prüfen).
Piper und die Stimme werden erst geladen, wenn sie gebraucht werden.
"""
import os
import subprocess
import sys
import wave

from .einstellungen import STIMMEN, KitFehler
from .sprache import INHALT, c, t

# Name in einstellungen.yml → (Piper-Modell, Sprechstil im Modell)
SPRECHER = {
    "thorsten": ("de_DE-thorsten-high", None),
    "thorsten_ruhig": ("de_DE-thorsten_emotional-medium", "neutral"),
    "thorsten_fluestern": ("de_DE-thorsten_emotional-medium", "whisper"),
    "thorsten_muede": ("de_DE-thorsten_emotional-medium", "sleepy"),
    "karlsson": ("de_DE-karlsson-low", None),
    "libritts": ("en_US-libritts_r-medium", None),
    "piper_es": ("es_ES-davefx-medium", None),
    "piper_fr": ("fr_FR-siwis-medium", None),
    "piper_it": ("it_IT-riccardo-x_low", None),
    "piper_pt": ("pt_BR-faber-medium", None),
    "piper_nl": ("nl_BE-nathalie-medium", None),
    "piper_pl": ("pl_PL-darkman-medium", None),
    "piper_tr": ("tr_TR-dfki-medium", None),
}
# Offline-Stimmen je Inhaltssprache (die erste ist der Rückfall, wenn die Online-Stimme ausfällt)
PIPER_JE_SPRACHE = {
    "de": ("thorsten", "thorsten_ruhig", "thorsten_fluestern", "thorsten_muede", "karlsson"),
    "en": ("libritts",), "es": ("piper_es",), "fr": ("piper_fr",), "it": ("piper_it",), "pt": ("piper_pt",),
    "nl": ("piper_nl",), "pl": ("piper_pl",), "tr": ("piper_tr",),
}
RUECKFALL = PIPER_JE_SPRACHE[INHALT][0]
STIMME = SPRECHER[RUECKFALL][0]


def _piper_bereit(stimme=STIMME):
    try:
        import piper  # noqa: F401
    except ImportError:
        print(t("Installiere Piper (Sprecher) …", "Installing Piper (voice) …"))
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts==1.8.0"], check=True)
    modell = os.path.join(STIMMEN, stimme + ".onnx")
    if not os.path.exists(modell):
        os.makedirs(STIMMEN, exist_ok=True)
        print(t(f"Lade die Stimme {stimme} …", f"Downloading the voice {stimme} …"))
        ergebnis = subprocess.run([sys.executable, "-m", "piper.download_voices", stimme, "--download-dir", STIMMEN],
                                  capture_output=True, text=True, check=False)
        if ergebnis.returncode != 0 or not os.path.exists(modell):
            raise KitFehler(t("Die Sprecher-Stimme konnte nicht geladen werden. Beim nächsten Lauf wird es "
                              "erneut versucht (oder in einstellungen.yml sprecher: \"aus\").",
                              "The voice could not be downloaded. The next run tries again "
                              "(or set voice: \"off\" in einstellungen.yml)."))
    return modell


# Klangfarben: werden nach der Sprachausgabe mit ffmpeg angewendet.
#   duester: ca. 2 Halbtöne tiefer, leichter Hall, gedämpfte Höhen (für Grusel)
#   hall:    nur Raumhall, Tonhöhe bleibt (für das Flüstern)
STIMMUNGEN = {
    "neutral": None,
    "duester": "asetrate={sr}*0.89,aresample={sr},aecho=0.8:0.6:45|110:0.25|0.15,lowpass=f=6500,"
               "acompressor=threshold=0.1:ratio=3:attack=5:release=80,volume=1.6",
    "hall": "aecho=0.8:0.7:60|140:0.22|0.12,lowpass=f=8000",
    "ruhig": "lowpass=f=9000,aecho=0.8:0.5:30:0.12",
}
# Langsameres Sprechen je Klang (Piper "length_scale": größer = langsamer, klingt natürlich)
TEMPO = {"neutral": 1.0, "duester": 1.25, "hall": 1.15, "ruhig": 1.12}
DUESTER_WOERTER = ("düster", "duester", "grusel", "horror", "spannend", "unheimlich", "mystery", "dunkel", "schaurig",
                   "dark", "creepy", "scary", "spooky", "eerie", "haunted", "sinister", "thriller", "true crime")
RUHIG_WOERTER = ("ruhig", "nachdenklich", "poetisch", "calm", "reflective", "poetic", "peaceful", "gentle",
                 "mindful", "soothing")


def sprecher_waehlen(wert, klang):
    """Nur noch für ältere Einstellungen mit sprecher: "auto": die erste Stimme der Inhaltssprache
    (Englisch bei düster: Christopher). Neue Einstellungen nennen die Stimme fest."""
    if wert != "auto":
        return wert
    if INHALT == "en" and klang == "duester":
        return "christopher"
    return STANDARD_EDGE


def erlaubte_sprecher():
    """Stimmen, die zur Inhaltssprache passen (plus "aus" und für alte Einstellungen "auto")."""
    return ("auto", *STIMMKATALOG.get(INHALT, {}), *PIPER_JE_SPRACHE[INHALT], "aus")


def stimmen_liste():
    """[(Name, Beschreibung)] der Stimmen in der Inhaltssprache, für Meldungen und die Anleitung."""
    aus = [(name, f"{info[1]}, {info[2]}") for name, info in STIMMKATALOG.get(INHALT, {}).items()]
    return aus + [(name, t("offline", "offline")) for name in PIPER_JE_SPRACHE[INHALT]]


def stimmung_waehlen(wert, stil=""):
    """'auto' leitet die Klangfarbe aus dem Ton des Accounts ab."""
    if wert != "auto":
        return wert
    stil = (stil or "").lower()
    if any(w in stil for w in DUESTER_WOERTER):
        return "duester"
    if any(w in stil for w in RUHIG_WOERTER):
        return "ruhig"
    return "neutral"


def klang_anwenden(pfad, stimmung):
    """Wendet die Klangfarbe auf eine WAV-Datei an (in place)."""
    # Lautheit angleichen (Flüstern ist sonst deutlich leiser als Musik und Untertitel-Tempo)
    vorlage = ",".join(f for f in (STIMMUNGEN.get(stimmung), "loudnorm=I=-16:TP=-1.5:LRA=11") if f)
    from .video import ffmpeg_bereit

    ffmpeg_bereit()
    with wave.open(pfad, "rb") as w:
        sr = w.getframerate()
    roh = pfad + ".roh.wav"
    os.replace(pfad, roh)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", roh, "-af", vorlage.format(sr=sr), "-ar", str(sr), pfad],
                   check=True)
    os.remove(roh)


# ---- Natürliche Microsoft-Neural-Stimmen über edge-tts (kostenlos, kein Konto, braucht Internet)
# Name in einstellungen.yml → (Stimme bei Microsoft, Geschlecht, Land/Region). Die erste je Sprache ist der Standard.
STIMMKATALOG = {
    "de": {"killian": ("de-DE-KillianNeural", "m", "DE"), "conrad": ("de-DE-ConradNeural", "m", "DE"),
           "florian": ("de-DE-FlorianMultilingualNeural", "m", "DE"), "katja": ("de-DE-KatjaNeural", "w", "DE"),
           "amala": ("de-DE-AmalaNeural", "w", "DE"), "seraphina": ("de-DE-SeraphinaMultilingualNeural", "w", "DE"),
           "jonas": ("de-AT-JonasNeural", "m", "AT"), "ingrid": ("de-AT-IngridNeural", "w", "AT"),
           "jan": ("de-CH-JanNeural", "m", "CH"), "leni": ("de-CH-LeniNeural", "w", "CH")},
    "en": {"andrew": ("en-US-AndrewNeural", "m", "US"), "christopher": ("en-US-ChristopherNeural", "m", "US"),
           "guy": ("en-US-GuyNeural", "m", "US"), "brian": ("en-US-BrianNeural", "m", "US"),
           "thomas": ("en-GB-ThomasNeural", "m", "GB"), "ryan": ("en-GB-RyanNeural", "m", "GB"),
           "emma": ("en-US-EmmaNeural", "w", "US"), "ava": ("en-US-AvaNeural", "w", "US"),
           "sonia": ("en-GB-SoniaNeural", "w", "GB"), "natasha": ("en-AU-NatashaNeural", "w", "AU")},
    "es": {"alvaro": ("es-ES-AlvaroNeural", "m", "ES"), "elvira": ("es-ES-ElviraNeural", "w", "ES"),
           "jorge": ("es-MX-JorgeNeural", "m", "MX"), "dalia": ("es-MX-DaliaNeural", "w", "MX"),
           "tomas": ("es-AR-TomasNeural", "m", "AR"), "elena": ("es-AR-ElenaNeural", "w", "AR"),
           "gonzalo": ("es-CO-GonzaloNeural", "m", "CO"), "salome": ("es-CO-SalomeNeural", "w", "CO")},
    "fr": {"henri": ("fr-FR-HenriNeural", "m", "FR"), "remy": ("fr-FR-RemyMultilingualNeural", "m", "FR"),
           "denise": ("fr-FR-DeniseNeural", "w", "FR"), "eloise": ("fr-FR-EloiseNeural", "w", "FR"),
           "vivienne": ("fr-FR-VivienneMultilingualNeural", "w", "FR"), "antoine": ("fr-CA-AntoineNeural", "m", "CA"),
           "sylvie": ("fr-CA-SylvieNeural", "w", "CA")},
    "it": {"diego": ("it-IT-DiegoNeural", "m", "IT"), "giuseppe": ("it-IT-GiuseppeMultilingualNeural", "m", "IT"),
           "elsa": ("it-IT-ElsaNeural", "w", "IT"), "isabella": ("it-IT-IsabellaNeural", "w", "IT")},
    "pt": {"antonio": ("pt-BR-AntonioNeural", "m", "BR"), "francisca": ("pt-BR-FranciscaNeural", "w", "BR"),
           "thalita": ("pt-BR-ThalitaMultilingualNeural", "w", "BR"), "duarte": ("pt-PT-DuarteNeural", "m", "PT"),
           "raquel": ("pt-PT-RaquelNeural", "w", "PT")},
    "nl": {"maarten": ("nl-NL-MaartenNeural", "m", "NL"), "colette": ("nl-NL-ColetteNeural", "w", "NL"),
           "fenna": ("nl-NL-FennaNeural", "w", "NL"), "arnaud": ("nl-BE-ArnaudNeural", "m", "BE"),
           "dena": ("nl-BE-DenaNeural", "w", "BE")},
    "pl": {"marek": ("pl-PL-MarekNeural", "m", "PL"), "zofia": ("pl-PL-ZofiaNeural", "w", "PL")},
    "tr": {"ahmet": ("tr-TR-AhmetNeural", "m", "TR"), "emel": ("tr-TR-EmelNeural", "w", "TR")},
}
EDGE_STIMMEN = {name: info[0] for sprache in STIMMKATALOG.values() for name, info in sprache.items()}
STANDARD_EDGE = next(iter(STIMMKATALOG[INHALT]))
# Klang je Stimmung: Tempo und Tonhöhe direkt bei der Stimme, danach Feinschliff mit ffmpeg.
#   duester: tiefe Erzählerstimme. Tonhöhe ca. 13 % tiefer bei gleichem Tempo, Bass, Hall.
EDGE_KLANG = {
    "duester": {"rate": "+4%", "pitch": "-6Hz", "faktor": 0.87, "bass": 5, "hall": "0.85:0.6:70|140:0.16|0.08"},
    "ruhig": {"rate": "-6%", "pitch": "-2Hz", "faktor": 1.0, "bass": 2, "hall": "0.8:0.5:30:0.1"},
    "neutral": {"rate": "+0%", "pitch": "+0Hz", "faktor": 1.0, "bass": 0, "hall": ""},
}


def _edge_filter(k):
    kette = []
    if abs(k["faktor"] - 1.0) > 1e-3:
        kette.append(f"asetrate=24000*{k['faktor']},aresample=44100,atempo={1 / k['faktor']:.5f}")
    else:
        kette.append("aresample=44100")
    kette += [f"equalizer=f=110:t=q:w=1:g={k['bass']}", "equalizer=f=4000:t=q:w=1.5:g=-3", "highpass=f=50",
              "acompressor=threshold=-20dB:ratio=3:attack=8:release=250:makeup=2"]
    if k["hall"]:
        kette.append(f"aecho={k['hall']}")
    kette.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    return ",".join(kette)


def _rate(basis, tempo):
    """Sprechtempo aus einstellungen.yml (1.1 = langsamer) mit dem Tempo des Klangs verrechnen."""
    prozent = int(basis.rstrip("%")) + round((1 / tempo - 1) * 100)
    return f"{prozent:+d}%"


class EdgeSprecher:
    def __init__(self, tempo=1.0, stimmung="neutral", name=STANDARD_EDGE):
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            print(t("Installiere edge-tts (Sprecher) …", "Installing edge-tts (voice) …"))
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "edge-tts==7.3.1"], check=True)
        from .video import ffmpeg_bereit

        ffmpeg_bereit()
        self.stimme = EDGE_STIMMEN.get(name, EDGE_STIMMEN[STANDARD_EDGE])
        self.klang = EDGE_KLANG.get(stimmung, EDGE_KLANG["neutral"])
        self.tempo, self.stimmung = tempo, stimmung
        self.rate = _rate(self.klang["rate"], tempo)

    def sprechen(self, text, ziel):
        import asyncio
        import time

        import edge_tts

        roh = ziel + ".mp3"
        sauber = _sprechtext(text)
        for versuch in range(3):  # der Dienst liefert gelegentlich kurz kein Audio
            try:
                com = edge_tts.Communicate(sauber, self.stimme, rate=self.rate, pitch=self.klang["pitch"],
                                           proxy=os.environ.get("HTTPS_PROXY") or None)
                asyncio.run(com.save(roh))
                break
            except Exception:
                if versuch == 2:
                    raise
                time.sleep(3 * (versuch + 1))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", roh, "-af", _edge_filter(self.klang),
                        "-ar", "44100", "-ac", "1", ziel], check=True)
        os.remove(roh)
        return wav_laenge(ziel)


def _sprechtext(text):
    """Text für die Online-Stimme: ohne Markierungen und Sonderzeichen, an denen sie scheitern kann."""
    import re

    t = text.replace("*", "").replace("—", ", ").replace("–", ", ").replace("…", "...")
    t = re.sub(r"[“”„\"«»]", "", t)
    t = re.sub(r"[^\w\s.,;:!?'()%&/+-]", " ", t)
    return re.sub(r"\s+", " ", t).strip() or "..."


def ersatz(tempo=1.0, stimmung="neutral"):
    """Offline-Stimme, wenn die Online-Stimme mitten im Reel ausfällt."""
    return Sprecher(tempo, stimmung, RUECKFALL)


def erstellen(tempo=1.0, stimmung="neutral", name=STANDARD_EDGE):
    """Baut den passenden Sprecher. Klappt die Online-Stimme nicht (kein Internet o.ä.), übernimmt Piper."""
    if name in EDGE_STIMMEN:
        try:
            s = EdgeSprecher(tempo, stimmung, name)
            os.makedirs(STIMMEN, exist_ok=True)
            s.sprechen("Test.", os.path.join(STIMMEN, "_test.wav"))
            return s
        except Exception as e:  # noqa: BLE001  Rückfall statt Abbruch
            print(t(f"Sprecher {name} nicht erreichbar ({e}), nehme die Offline-Stimme.",
                    f"Voice {name} not reachable ({e}), using the offline voice instead."))
            name = RUECKFALL
    return Sprecher(tempo, stimmung, name)


class Sprecher:
    def __init__(self, tempo=1.0, stimmung="neutral", name=RUECKFALL):
        if name == "thorsten_fluestern" and stimmung == "duester":
            stimmung = "hall"  # Flüstern nicht tiefer stellen, das klingt sonst verzerrt
        self.stimmung = stimmung
        datei, stil = SPRECHER.get(name, SPRECHER[RUECKFALL])
        modell = _piper_bereit(datei)  # installiert Piper bei Bedarf, darum erst danach importieren
        import importlib

        importlib.invalidate_caches()
        from piper import PiperVoice, SynthesisConfig

        self.stimme = PiperVoice.load(modell)
        sprecher_id = None
        if stil:
            ids = getattr(self.stimme.config, "speaker_id_map", None) or {}
            sprecher_id = ids.get(stil, 0)
        self.config = SynthesisConfig(length_scale=tempo * TEMPO.get(stimmung, 1.0), speaker_id=sprecher_id)

    def sprechen(self, text, ziel):
        """Schreibt eine WAV-Datei und gibt ihre Länge in Sekunden zurück."""
        with wave.open(ziel, "wb") as wav:
            self.stimme.synthesize_wav(text.replace("*", ""), wav, syn_config=self.config)
        klang_anwenden(ziel, self.stimmung)
        return wav_laenge(ziel)


def wav_laenge(pfad):
    with wave.open(pfad, "rb") as w:
        return w.getnframes() / float(w.getframerate())


PROBE_TEXT = c("Um Mitternacht hörst du Schritte im leeren Sanatorium. "
               "Doch als du die Tür öffnest, ist der Flur voller Staub, ohne eine einzige Spur.",
               "At midnight you hear footsteps in the empty sanatorium. "
               "But when you open the door, the hallway is covered in dust, without a single footprint.")
KLANG_NAMEN = {"neutral": t("normal", "normal"), "duester": t("duester", "dark"), "ruhig": t("ruhig", "calm")}


def _proben():
    """(Dateiname, Sprecher, Klang): jede Stimme der Inhaltssprache normal, dazu die ersten Stimmen
    je Geschlecht düster und ruhig, und die Offline-Stimmen."""
    proben, nr = [], 1
    stimmen = STIMMKATALOG.get(INHALT, {})
    for name in stimmen:
        proben.append((f"{nr:02d}_{name}_{KLANG_NAMEN['neutral']}", name, "neutral"))
        nr += 1
    erste = [next((n for n, i in stimmen.items() if i[1] == g), None) for g in ("m", "w")]
    for name in [n for n in erste if n]:
        for klang in ("duester", "ruhig"):
            proben.append((f"{nr:02d}_{name}_{KLANG_NAMEN[klang]}", name, klang))
            nr += 1
    for name in PIPER_JE_SPRACHE[INHALT]:
        klang = "duester" if name == "thorsten_fluestern" else "neutral"
        proben.append((f"{nr:02d}_{name}_offline", name, klang))
        nr += 1
    return proben


PROBEN = _proben()


def stimmproben(ordner):
    """Spricht denselben Satz mit allen Stimmen, als M4A zum Anhören am Handy."""
    from .video import ffmpeg_bereit

    ffmpeg_bereit()
    os.makedirs(ordner, exist_ok=True)
    fertig = []
    for name, sprecher, klang in PROBEN:
        try:
            wav = os.path.join(ordner, t(f"stimme_{name}.wav", f"voice_{name}.wav"))
            erstellen(1.0, klang, sprecher).sprechen(PROBE_TEXT, wav)
            m4a = wav[:-4] + ".m4a"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-c:a", "aac", "-b:a", "128k", m4a], check=True)
            os.remove(wav)
            fertig.append(m4a)
            print(t(f"Stimmprobe erstellt: {os.path.basename(m4a)}", f"Voice sample created: {os.path.basename(m4a)}"))
        except Exception as e:  # noqa: BLE001  eine fehlende Stimme soll die anderen nicht aufhalten
            print(t(f"Stimmprobe {name} fehlgeschlagen: {e}", f"Voice sample {name} failed: {e}"))
    return fertig
