"""Prüft alle Stimmen des Kits und erzeugt Hörproben (für die Setup-App). Nicht Teil des Kits.

    python werkzeuge/stimmen_pruefen.py ZIELORDNER [--piper]

1. Gibt es jede Microsoft-Stimme aus sprecher.STIMMKATALOG wirklich (edge-tts list_voices)?
2. Je Stimme eine kurze Hörprobe (M4A, mono) mit dem Probesatz in ihrer Sprache: ZIELORDNER/<sprache>_<name>.m4a
3. Mit --piper: lassen sich alle Offline-Stimmen (Piper) herunterladen?
Beendet sich mit Fehlercode, wenn eine Stimme fehlt.
"""
import asyncio
import os
import subprocess
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from autopilot import sprecher  # noqa: E402
from autopilot.uebersetzungen import TEXTE  # noqa: E402

PROBE_DE = ("Um Mitternacht hörst du Schritte im leeren Sanatorium. Doch als du die Tür öffnest, ist der Flur "
            "voller Staub, ohne eine einzige Spur.")
PROBE_EN = ("At midnight you hear footsteps in the empty sanatorium. But when you open the door, the hallway is "
            "covered in dust, without a single footprint.")


def probetext(sprache):
    if sprache == "de":
        return PROBE_DE
    if sprache == "en":
        return PROBE_EN
    return TEXTE[sprache][PROBE_EN]


async def main(ziel, piper):
    import edge_tts

    os.makedirs(ziel, exist_ok=True)
    try:
        vorhanden = {v["ShortName"] for v in await edge_tts.list_voices()}
    except Exception:  # noqa: BLE001
        vorhanden = set()
    fehlt = []
    for sprache, stimmen in sprecher.STIMMKATALOG.items():
        for name, (kennung, geschlecht, land) in stimmen.items():
            if kennung not in vorhanden:
                print(f"(nicht in der Stimmenliste: {kennung}, versuche trotzdem)")
            mp3 = os.path.join(ziel, f"{sprache}_{name}.mp3")
            for versuch in range(4):
                try:
                    await edge_tts.Communicate(probetext(sprache), kennung).save(mp3)
                    if os.path.getsize(mp3) > 2000:
                        break
                    raise RuntimeError("leere Datei")
                except Exception as exc:  # noqa: BLE001
                    if os.path.exists(mp3):
                        os.remove(mp3)
                    if versuch == 3:
                        fehlt.append(f"{sprache}/{name}: {kennung} ({exc})")
                        print(f"FEHLT {sprache}/{name}: {kennung} ({exc})")
                    await asyncio.sleep(5 * (versuch + 1))
            if os.path.exists(mp3):
                m4a = mp3[:-4] + ".m4a"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-ac", "1", "-c:a", "aac", "-b:a", "48k",
                                m4a], check=True)
                os.remove(mp3)
                print(f"ok {sprache}/{name} ({geschlecht}, {land}) {os.path.getsize(m4a) // 1024} KB")
    if piper:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts==1.8.0"], check=True)
        for name, (modell, _) in sprecher.SPRECHER.items():
            erg = subprocess.run([sys.executable, "-m", "piper.download_voices", modell, "--download-dir",
                                  os.path.join(ziel, "_piper")], capture_output=True, text=True, check=False)
            gut = erg.returncode == 0 and os.path.exists(os.path.join(ziel, "_piper", modell + ".onnx"))
            print(("ok" if gut else "FEHLT") + f" piper {name}: {modell}")
            if not gut:
                fehlt.append(f"piper {name}: {modell} {erg.stderr[-200:]}")
    if fehlt:
        print("\nFehlende Stimmen:\n" + "\n".join(fehlt))
        sys.exit(1)
    print("\nAlle Stimmen vorhanden.")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], "--piper" in sys.argv))
