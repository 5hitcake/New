"""Baut die Kit-ZIPs für Käufer (nicht Teil des Kits).

    python werkzeuge/kit_bauen.py            # baut dist/insta-autopilot-v<VERSION>.zip und ...-en-v<VERSION>.zip
    python werkzeuge/kit_bauen.py --tests    # baut und lässt die Tests im gebauten deutschen Kit laufen

Inhalt: Programm (autopilot/), Schriften, Bibeln, requirements.txt, pyproject.toml, .gitignore aus diesem
Repository, dazu die Vorlagen und Erklärdateien aus kit/de bzw. kit/en (Einstellungsdatei, README, LIESMICH …).
Die Einstellungsdatei und posts.csv dieses Repositorys (Jans eigener Account) kommen NICHT ins Kit.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
ZIEL = os.path.join(REPO, "dist")

ORDNER_EN = {"schriften": "fonts", "daten": "data"}


def version():
    with open(os.path.join(REPO, "autopilot", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'VERSION = "([^"]+)"', f.read()).group(1)


def bauen(sprache, basis):
    kit = os.path.join(basis, "insta-autopilot")
    shutil.copytree(os.path.join(REPO, "kit", sprache), kit)
    shutil.copytree(os.path.join(REPO, "autopilot"), os.path.join(kit, "autopilot"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    schriften = os.path.join(kit, ORDNER_EN["schriften"] if sprache == "en" else "schriften")
    shutil.copytree(os.path.join(REPO, "schriften"), schriften)
    daten = os.path.join(kit, ORDNER_EN["daten"] if sprache == "en" else "daten")
    os.makedirs(daten, exist_ok=True)
    open(os.path.join(daten, ".gitkeep"), "w").close()
    for bibel in ("luther1912.json.gz", "web.json.gz"):  # beide: die Inhaltssprache ist frei wählbar
        shutil.copy(os.path.join(REPO, "daten", bibel), daten)
    for datei in ("requirements.txt", "pyproject.toml", ".gitignore"):
        shutil.copy(os.path.join(REPO, datei), kit)
    if sprache == "de":
        os.makedirs(os.path.join(kit, ".github", "workflows"), exist_ok=True)
        shutil.copy(os.path.join(REPO, ".github", "workflows", "autopilot.yml"),
                    os.path.join(kit, ".github", "workflows", "autopilot.yml"))
        shutil.copy(os.path.join(REPO, ".github", "workflows", "autopilot.yml"),
                    os.path.join(kit, "hilfe", "autopilot.yml"))
    return kit


def zippen(kit, name):
    os.makedirs(ZIEL, exist_ok=True)
    pfad = os.path.join(ZIEL, name)
    if os.path.exists(pfad):
        os.remove(pfad)
    oben = os.path.dirname(kit)
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
        for wurzel, ordner, dateien in os.walk(kit):
            ordner.sort()
            for datei in sorted(dateien):
                voll = os.path.join(wurzel, datei)
                z.write(voll, os.path.relpath(voll, oben))
    return pfad


def main():
    v = version()
    ergebnisse = []
    for sprache, name in (("de", f"insta-autopilot-v{v}.zip"), ("en", f"insta-autopilot-en-v{v}.zip")):
        basis = tempfile.mkdtemp(prefix=f"kit_{sprache}_")
        kit = bauen(sprache, basis)
        if "--tests" in sys.argv and sprache == "de":
            shutil.copytree(os.path.join(REPO, "tests"), os.path.join(kit, "tests"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            open(os.path.join(kit, "tests", "__init__.py"), "a").close()
            en = bauen("en", tempfile.mkdtemp(prefix="kit_en_test_"))
            shutil.copytree(en, os.path.join(kit, "_en"))
            code = subprocess.call([sys.executable, "-m", "pytest", "-q", *[a for a in sys.argv[1:] if a != "--tests"]],
                                   cwd=kit)
            shutil.rmtree(os.path.join(kit, "tests"))
            shutil.rmtree(os.path.join(kit, "_en"))
            if code:
                sys.exit(code)
        for rest in (".pytest_cache", "ausgabe", ".woerterbuch", ".stimmen"):
            shutil.rmtree(os.path.join(kit, rest), ignore_errors=True)
        ergebnisse.append(zippen(kit, name))
    for pfad in ergebnisse:
        print(pfad, os.path.getsize(pfad) // 1024, "KB")


if __name__ == "__main__":
    main()
