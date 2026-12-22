# Insta Autopilot

Posts to your Instagram account automatically. You choose a content type:
texts as image/story/Reel, voiced AI Reels with a narrator, or Reels from your own photos and videos.
Runs for free on GitHub, your computer does not need to be on. Posting uses the
official Instagram API, no login bot.

**Step-by-step setup (phone and PC):** https://claude.ai/artifact/SKwq6Vi1sX5teaaUFcTyxq

## What you adjust later

| File / folder | What for |
|---|---|
| `settings.yml` | Content type, account name, times, colours, hashtags, topic of the stories |
| `content/posts.csv` | Your own texts (edit with Excel, Numbers or Google Sheets) |
| `media/` | Your photos and videos (content type "own_media") |
| `sources/` | Optional: your own PDFs, texts and websites as a source |
| `backgrounds/` | Optional: your own background photos for text posts |
| `music/` | Optional: music for Reels (which one is set in `settings.yml` under `reel → music`) |
| `content/pronunciation.txt` | Optional: how the narrator pronounces difficult names |

Please do not change anything else (`autopilot/`, `.github/`, `fonts/`, `data/`).

## Start by hand

Tab **Actions** → **Instagram Autopilot** → **Run workflow** → choose an action:

- `check-setup`: checks whether everything is set up correctly (unpacks the kit the first time)
- `preview`: creates everything to look at, **posts nothing**
- `voice-samples`: creates a short sample of every narrator voice
- `image-styles`: creates one example image per image style
- `post-now`: posts the main post right away (and the story, if active)
- `post-story-now`: posts only the story
- `renew-token`: renews the Instagram access by hand
- `kit-update`: installs a new kit version (upload the new ZIP first)

## New in version 3.1

- Posts in 9 languages: `content_language` in `settings.yml` (English, Spanish, French, Italian, Portuguese,
  Dutch, Polish, Turkish, German), with matching voices
- Every AI image is checked and recreated if faulty (text in the image, deformed hands, wrong number of legs …)
- Better image model (FLUX.2)
- Proofreading for every voiced Reel: spelling, transitions, hook and closing question
- Pronunciation list for difficult names (`content/pronunciation.txt`)
- Posts are created up to 3 hours in advance and published on time
- You choose the voice and the music, nothing is random (`reel → music`)
- At most 5 hashtags per post (new Instagram rule)
- Your own closing line for Reels (`stories → closing_line`)

Font Poppins: SIL Open Font License, see `fonts/OFL.txt`.
Bible verses: World English Bible (public domain).
Narrator voices: Microsoft neural voices via edge-tts (free, needs internet on GitHub). Offline fallback:
Piper voices of the content language. Spell-check dictionaries (Hunspell, github.com/wooorm/dictionaries) are
downloaded during the run and not distributed with the kit. Piper is installed during the run on GitHub and not distributed with the kit.
