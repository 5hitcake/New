# Insta-Autopilot

Postet automatisch auf deinen Instagram-Account. Du wählst eine Inhaltsart:
Sprüche als Bild/Story/Reel, KI-Story-Reels mit Sprecher oder Reels aus deinen eigenen Fotos und Videos.
Läuft kostenlos auf GitHub, dein Computer muss nicht an sein. Gepostet wird über die
offizielle Instagram-Schnittstelle, ohne Login-Bot.

**Schritt-für-Schritt-Einrichtung (Handy und PC):** https://claude.ai/artifact/GLU2SbSz1uYnk8syhFvss1

## Was du später anpasst

| Datei / Ordner | Wofür |
|---|---|
| `einstellungen.yml` | Inhaltsart, Account-Name, Uhrzeiten, Farben, Hashtags, Thema der Geschichten |
| `inhalte/posts.csv` | Deine Sprüche (mit Excel, Numbers oder Google Sheets bearbeiten) |
| `medien/` | Deine Fotos und Videos (Inhaltsart „eigene_medien“) |
| `hintergruende/` | Optional: eigene Hintergrundfotos für Zitat-Posts |
| `musik/` | Optional: Musik für Reels (welche, steht in `einstellungen.yml` unter `reel → musik`) |
| `inhalte/aussprache.txt` | Optional: so spricht der Sprecher schwierige Namen richtig aus |

Alles andere (`autopilot/`, `.github/`, `schriften/`, `daten/`) bitte nicht verändern.

## Von Hand starten

Reiter **Actions** → **Instagram Autopilot** → **Run workflow** → Aktion wählen:

- `setup-pruefen`: prüft, ob alles richtig eingerichtet ist (packt beim ersten Mal das Kit aus)
- `vorschau`: erzeugt alles zum Ansehen, **postet nichts**
- `jetzt-posten`: postet sofort den Haupt-Post (und die Story, falls aktiv)
- `jetzt-story-posten`: postet nur die Story
- `token-erneuern`: verlängert den Instagram-Zugang von Hand
- `stimmproben`: alle Stimmen deiner Inhaltssprache zum Anhören
- `bildstile`: dasselbe Motiv in allen Bildstilen

## Neu in Version 3.1

- Posts in 9 Sprachen: `inhaltssprache` in `einstellungen.yml` (Deutsch, Englisch, Spanisch, Französisch,
  Italienisch, Portugiesisch, Niederländisch, Polnisch, Türkisch), mit passenden Stimmen
- Jedes KI-Bild wird geprüft und bei Fehlern neu erzeugt (Schrift im Bild, verformte Hände, falsche Beinzahl …)
- Besseres Bildmodell (FLUX.2)
- Lektorat für jedes Sprecher-Reel: Rechtschreibung, Übergänge, Hook und Schlussfrage
- Aussprache-Liste für schwierige Namen (`inhalte/aussprache.txt`)
- Posts werden bis zu 3 Stunden vorher erstellt und pünktlich veröffentlicht
- Stimme und Musik wählst du fest aus, nichts ist zufällig (`reel → musik`)
- Höchstens 5 Hashtags pro Post (neue Instagram-Regel)
- Eigener Schlusssatz für Reels (`geschichten → abschluss`)

Schriftart Poppins: SIL Open Font License, siehe `schriften/OFL.txt`.
Bibelverse: Lutherbibel 1912 und World English Bible (gemeinfrei).
Sprecher: Microsoft-Neural-Stimmen über edge-tts (kostenlos, braucht auf GitHub Internet). Offline-Ersatz:
Piper-Stimmen der Inhaltssprache, z.B. „Thorsten“ (Thorsten Müller, Datensatz CC0). Piper wird beim Lauf
auf GitHub installiert und nicht mit dem Kit verteilt. Die Wörterbücher für die Rechtschreibprüfung
(Hunspell, github.com/wooorm/dictionaries) werden beim Lauf geladen und nicht mit dem Kit verteilt.
