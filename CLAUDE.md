# CLAUDE.md

Besides the old SharePoint app in the repo root, this branch holds the pipeline for
"Who wins?" TikTok animal videos, in `wiewint/`.

## Language
- Chat with the user in **Dutch**.
- Everything **in the videos** (on-screen text, voice-over, captions) is **English**.
- Code, comments, docs and commit messages: English.

## Tools
- Python 3.13, `pytest` for tests.
- Blender as a Python module: `pip install bpy` (bpy 5.3.1). There is no `blender` binary;
  scripts run headless with `python3 script.py`.
  - Eevee needs OpenGL: in the container `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0`
    (software rendering via Mesa/llvmpipe: slow, but it works).
  - The realistic scene (`fight.py`) at half resolution with 1 sample takes about 7 s per frame.
    Far-away trees must not cast shadows (that doubles render time).
  - Start long renders in the background with a generous timeout (≥ 1 hour).
- ffmpeg 6.1 (`/usr/bin/ffmpeg`, `ffprobe`).
- 3D models: free **CC BY** models from Sketchfab, fetched with `assets.py` (the user's API token is
  injected by the network proxy for `api.sketchfab.com`; never store the key). Only CC BY:
  NonCommercial models (most WildMesh demos) may not be used in monetized videos.
  Every video description must include `assets.credits(...)`.
- TTS: free (edge-tts or Piper). Word timing: Whisper (step 4).
- No paid services until the videos earn money (`seedance.py` stays dormant, cost guard $2).

## Formats
1. **1 vs 1**: two animals, who wins a hypothetical fight?
2. **1 vs N**: how many animals of species A does it take to beat one animal B?
   The count steps up to the tipping point (binary search in `matchup.py`).

## Pipeline
1. `wiewint/animals.json`: animal stats with **sources per animal** and an `uncertain` list.
2. `wiewint/matchup.py`: winner + tipping point, JSON output (`winner`, `number`, `reason`).
3. `wiewint/fight.py`: realistic scene: real rigged models (`models.py`, `assets.py`) in a meadow
   (`environment.py`), 1080x1920, 30 fps; stats panel with growing bars; stylized fight; result.
   `animals3d.py` is a procedural fallback for animals without a model.
4. Voice-over (free TTS) + Whisper word timing → animated captions.
5. ffmpeg → mp4. One command: `python make_video.py lion tiger` (`make_video.py`).

## Video structure
Hook in the first 2 s → animals side by side with stats → stylized fight → result with reason →
"Disagree? Tell us in the comments!" / "Which fight next?".

## Rules
- Stylized, **not bloody**: shakes, jumps, impact stars, K.O. No blood or wounds.
- **No "according to our model" disclaimer.** We go with our own take; people who disagree
  can say so in the comments.
- Animations must be detailed and look good: real models, real animations, no blocky placeholders.
- Numbers must be correct: every animal has `sources`; uncertain values are in `uncertain`
  (shown with a "~"). `weapons`, `armor` and `teamwork` are model scores (0–10 / 0–1), not
  measurements. Don't change a number without a source; add a new animal only with a source.
- Work step by step: show stills/storyboard first, the user judges before a video is rendered.
- Rendered output (`wiewint/out/`) and downloaded models (`wiewint/assets/`) are not committed.

## Commands
```bash
cd wiewint
python3 -m pytest -q                          # tests
python3 matchup.py lion tiger                 # 1 vs 1
python3 matchup.py --group bull elephant      # 1 vs N: how many bulls vs 1 elephant?
python3 assets.py                             # download all models (needs the Sketchfab token)
python3 fight.py lion tiger --storyboard      # key frames for approval
python3 fight.py lion tiger --fast            # quick preview clip (half res, 1 sample)
python3 fight.py lion tiger                   # full-resolution clip (no voice)
python3 make_video.py lion tiger --storyboard # 5 key frames with the final timing
python3 make_video.py lion tiger --fast       # preview video with voice, captions, sound
python3 make_video.py lion tiger              # final video + description (hashtags, credits)
python3 make_video.py --group wolf grizzly    # 1 vs N video
```

## Photo montage (preferred style)
- `wiewint/montage.py`: real CC photos from Wikimedia Commons (`photos.py`, licence allowlist
  CC0/PD/CC BY/CC BY-SA, credits in the description; videos are licensed CC BY-SA 4.0),
  cut-outs with rembg, rounds + scoreboard, health-bar fight, winner screen. Renders in ~4 min.
- `python3 photos.py search "male lion"` lists candidates; pick by hand in `photos.PHOTOS`
  (0 portrait, 1 body, 2 action) and set `montage.FACING`; then `python3 photos.py fetch` and
  `python3 photos.py cut` (rembg cut-outs into `assets/photos/cut/`).
- `python3 montage.py lion tiger --storyboard` / `python3 montage.py lion tiger`.
- Wikimedia rate-limits: use standard thumbnail widths (1920) and a descriptive User-Agent. After a 429: one request at a time, wait >= 90 s;
  the thumbnails on thumb.wikimedia.org work when originals on upload.wikimedia.org are refused.

## Animal World Cup (tournament series)
- `wiewint/tournament.py`: 8 animals (7 core + first reserve with all 3 photos), seeded by power,
  quarter-finals → semi-finals → final (7 videos). Ring names in `NICKNAMES`.
- Each match video (~31 s): tournament hook, red/blue corner intro, fast rounds (only the winner is
  spoken, numbers on screen), bell + fight, "GOES THROUGH!"/"CHAMPION!", bracket end screen with the
  next match. Descriptions say "Match n of 7".
- Arenas (`tournament.ARENA`, per match): savanna, river, jungle, forest. `matchup.duel(a, b, arena)`
  applies home-turf model scores (x1.25 home; river: semi-aquatic x1.5, land animals x0.8; semi-aquatic
  on land x0.85). `habitat`/`aquatic` in `animals.json` are sourced; the multipliers are model scores.
- Subtle monster-battle-game vibe (original, no franchise names/art/phrases): habitat "type" badges,
  arena reveal screen, encounter flash, retro battle text box ("TIGER USES POUNCE!", `tournament.MOVES`),
  green/yellow/red HP bars.
- `python3 tournament.py --storyboard 2` / `--render all` → `out/videos/awc_NN_a_b.mp4` + `.txt`.

## Rematch (user, 2027-01-01, after viewers disagreed with the World Cup final)
- `wiewint/rematch.py` + `rematch.json`: elephant vs hippo on the savanna. Viewers' comments (without names), real footage of what changes,
  a fight with its own course, 1:1. `python3 rematch.py --storyboard` / `python3 rematch.py` -> `elephant_hippo_rematch_photo.mp4`.

## Population ranking (format 3)
- `wiewint/population.py` + `wiewint/populations.json`: "Which country has the most <animal>?" Music only, no
  voice. One tower per country (flag colours, flag on top, name + survey label + rank at the base), rising
  from the smallest number to #1 (~2.35 s each); the height scale zooms out so the newest tower fits, with
  gridlines; #1 gets rays, then an overview of all towers and a comment prompt.
- Videos are at least 62 s (TikTok Creator Rewards needs > 1 min): the step per country stretches (max 4.5 s).
- Against YouTube's "inauthentic/repetitive content" rule every video needs real added value: sourced
  "DID YOU KNOW?" cards (`fact` per country, `world` for the overview, each with a `source`), its own photo
  (`photo`, `photo_i`), and spacing between posts (mix with other formats, 2-3 rankings a week).
- Every country needs a `source` and `year`; methods and years differ, so the label shows them on screen.
  `approx: true` shows a "~" (ranges: midpoint). Flags from Wikimedia Commons in `assets/photos/flags/`.
- `python3 population.py elephant --storyboard` / `python3 population.py elephant` → `out/videos/pop_<animal>.mp4`.
- Web research: only WebSearch works here (ourworldindata.org, iucn.org etc. are blocked for fetching).

## Animal stories (format 4: only with real pictures, user 2026-12-31)
- The user put Gustave (real photos, question as title) online on 2026-12-31: 1179 views in 10 h. The AI-picture stories (B6, Inky, Tsavo) got
  7-9 each. So: **new stories like Gustave are welcome; no more AI pictures.** One video is no proof yet: compare again after a month.
- Recipe: a notorious or mysterious real animal, real photos or footage, a question as title, > 60 s. `champawat` (6 Jan) and
  `gevaudan` (8 Jan) use Pixabay footage (`"format": "clip"`); `shark1916` (4 Jan) uses Commons photos, among them a 1916
  newspaper page with the real creek.
- The user does not want videos sitting private without a date: schedule everything that is finished, so that it gives data.
- Togo and Wojtek (AI pictures) still wait in `out/videos/hold/`; remake them with real photos rather than uploading them. History:
- `wiewint/story.py` + `wiewint/stories.json`: narrated true stories (evolution, migration, behaviour...).
  **Every story needs its own `structure`** (survival story, first person, countdown, heist, detective...): never
  reuse an earlier one. A recurring style or character is fine. Facts only with `sources`; estimates say so.
- Pictures: Qwen-Image on a free Hugging Face Space, ~8 a day, back 24 h after the last use (`--pictures`, rerun next day for the rest; prompts
  in `stories.json`). Animation is local: cut-out + filled background, wing beat (`wing`), rain/snow/stars, glow.
- `python3 story.py godwit --pictures | --storyboard | --preview 12`, then without flags → `story_<key>.mp4`.
- The user's brief for new stories: **exciting and engaging first**, based on true events. Telling may be dramatized
  (tension, thoughts, atmosphere), but never invent the key facts, and say "inspired by a true story" in the
  description when something is dramatized. No closing question or "which animal next?" text: we pick the stories.
- Never write "no blood"/"no mane" in a picture prompt: the model draws it. Describe what should be there. `layer: "flat"` = whole
  picture without cut-out, `layer: "empty"` = animal painted away.
- **On hold (2026-12-27):** the first two stories got almost no views (B6 5 in 2 days, Inky 0 in 4 h) while other formats got
  hundreds. Togo and Wojtek wait in `out/videos/hold/`; find the cause before making or uploading more. Cause unknown.
- **Test (2026-12-27):** `gustave` is told with real Commons photos (`photos` in `stories.json`, `photo` + `cam` per scene: the
  camera moves between two [centre x, centre y, height] boxes) and has a question as title. Compare its views with the AI-picture stories.
- Mix formats: footage videos, "Who wins?"/FFA, towers, quizzes; never the same format two days in a row.

## Examples the user sent (2026-12-31)
- Peregrine dive (youtube Dl1sWxLuDuk, 19.5M views, 53 s, AI footage with label): one animal, one number in the title and in the first frame
  (+320 km/h), few long shots that follow the dive, almost no text, opens on a frame of the climax so that it loops. But it is 90% of
  that channel's views; its other falcon videos got 2-10k, a near copy with 390 km/h 145k. A format to test, no recipe.
- NatGeo Animals reel (827k views): "Imagine sharing a bathroom with 800 roommates" (hippos in a shrinking pool): a human situation as the
  joke in the first line, then the biological reason. Fits our narrator and real footage.

## Difference videos (format 6)
- "Jaguar or leopard: can you tell the difference?" (user, 2026-12-27, after a WildFacts short with 500k views). An entry in
  `stories.json` with `"format": "diff"`; `duo` scenes show two real photos with a label (and a value), captions in between.
  `python3 story.py jaguar_leopard` → `out/videos/diff_jaguar_leopard.mp4`. The user also likes "Why X are more dangerous than Y"
  with moving footage: only with freely licensed clips (Commons has few; Pexels gives no new API keys now; Pixabay needs a free key).

## Footage videos (format 7)
- "Why jaguars are scarier than lions" (user, 2026-12-27, after a FleshlyPaws short with 13M views): narrated, moving clips.
  Entry in `stories.json` with `"format": "clip"` and `shots` per scene (clip id in `clips.json`, start second) → `clip_<key>.mp4`.
- Footage: Pixabay (Content License, free for commercial use; authors are credited in the description). `pixabay.py "male lion"` adds
  search results to `clips.json`; needs `PIXABAY_API_KEY` (in the environment settings, seen by new sessions only; never print it).
  Some clips are AI-generated or wrongly tagged (a "leopard" that is a cheetah): look at the frames.
- Framing: `python3 shot_sheet.py OUT_DIR key...` shows every shot at its start and end with the real crop and the caption box;
  use it before rendering. `cam` with two x-centres follows a moving animal. Tags stand under the caption, never on a head.
  Download slowly: bursts give 429. Look at frames first: heads in view, no black bars, no wounds. Portrait clips are the sharpest.

## Music (user, 2026-12-31: "every video has the same tune, not the same two notes for minutes")
- `wiewint/music.py`: 16 well-known public-domain pieces (Grieg, Bizet, Tchaikovsky, Satie...) written out as notes, played with FluidSynth
  (`apt-get install -y fluidsynth musescore-general-soundfont`, not kept between containers). **Really subtle** (user, 2026-12-31:
  the first mix, 13 dB under the voice, was "much too loud"): `music.under()` keeps it 27 dB under the voice, 21 dB in the pauses.
- `music_plan.json` fixes a piece per video, never the same within four videos: run `python3 remix.py plan` after scheduling new ones.
  **Bach's Prelude in C is banned** (`music.BLOCKED`, 2027-01-01): Content ID takes it for Procol Harum's "Repent Walpurgis" and blocks the
  video worldwide, although the piece is public domain. A new piece: upload one video with it early and look at "Restrictions" in Studio.
  `python3 remix.py mix [names]` gives finished mp4s a new sound track without rendering the pictures again. Never go back to `beat()`/`pad()`.

## Long documentaries (format 8; user, 2026-12-31: real videos, not Shorts, about extinct animals)
- A separate project (user, 2026-12-31): hooks, cliffhangers etc. belong here; the Shorts stay as they were, apart from the music.
- `wiewint/longform/`: `doc.py` (engine, 1920x1080), `maps.py` (relief maps with sea level and a shrinking range, flat or flying over), one
  `<key>.json` per film. From `wiewint/`: `python3 -m longform.doc thylacine --storyboard | --range 60 140 |` (nothing = whole film + .txt + .srt).
- Recipe: 8-12 min, cold open that breaks what people believe, open loops ("remember that number"), a guess with a timer, chapters, a question
  or twist at least every 80 s (`tests/test_longform.py`), numbers only with sources, maps say "simplified reconstruction".
- Texts and cuts follow the voice: `"on": "word"`. Real pictures only (Commons in `assets/longform/<key>/`, Pixabay footage), no AI pictures.
- Next ideas: great auk, dodo, Falkland wolf (warrah), cave bear, Australian megafauna, passenger pigeon, Steller's sea cow, moa.

## Quizzes (format 5)
- `wiewint/quiz.py` + `wiewint/quizzes.json`: three games: `zoom` (guess the animal from a close-up), `versus`
  (heavier/faster/harder bite, numbers from `animals.json`), `truefalse` (spoken claims, with `sources`). > 60 s.
- `edition` (user, 2026-12-28: repeat the genre of the channel's first quizzes, not the same videos): 18 s, three animals around a
  theme (easy, medium, hard), Pixabay clips, timer, "What's your score?". Title "Animal Quiz - <theme> Edition", as the June 2026 quizzes
  (400-1500 views each until all titles became the same). Text stands above or below the footage. `edition1` got 836 views in 29 h.
  2026-12-31: `edition2`-`edition6` (Night, Ocean, Baby, Arctic, Wild Cat) are public 4, 8, 12, 18 and 24 January; five "it's heavier"
  fights moved to 1-5 February (06:00). Look at every shot at 0.3 s steps: a head can leave the picture between two stills.
- The timer makes no sound (user, 2027-01-01: the ticks annoyed); only the reveal dings.
- `python3 quiz.py zoom1 --storyboard` / `python3 quiz.py zoom1` → `out/videos/quiz_zoom1.mp4`.

## Fight reasons need variety (user, 2026-12-29: for future videos; do not change the queued ones)
- "It's heavier" as the reason in every fight is boring. Cause: `matchup.main_reason` takes the largest factor, and `weight ** (2/3)`
  nearly always is; 18 of the 20 queued "Who wins?" fights end with it. Weight may stay a reason, but not video after video.
- Before making new fights: tell the win through something specific to that animal (weapon, bite, hide, speed, tactic, home turf),
  sourced where it is a fact and true to how the winner was chosen; never the same reason in two fights in a row.
- **The winner must be believable (viewers, 2026-12-31):** in the World Cup final the hippo beat the elephant and the comments disagreed
  ("Nope", "Hell nah", "Ele woopin his ah"). They have a point: only the river scores (hippo x1.5, elephant x0.8) turned it; without an
  arena the elephant wins clearly. An arena may decide a close fight, not overturn a big gap. Check every result by common sense first.
- Also pick match-ups where the lighter animal can really win or it is close, and vary the course of the fight, not only the sentence.

## Dinosaurs (idea for later: make nothing until the user says so, 2026-12-29)
- The user wants dinosaurs mixed into the existing genres (also instead of living animals), after TierZoo's short "Who Would Win?
  Allosaurus VS Elephant" (377k views in 13 days, 2:36). Keep alternating formats: dinosaurs are a theme, not a new daily series.
- That short credits a writer/animator and a storyboard artist, on a channel with 3.96M subscribers: the views are no proof that AI
  pictures work. Our own AI-picture stories got 5, 0 and 0 views. So start with one test video.
- Fits: "Who wins?" dinosaur vs living animal, difference videos, "Dinosaur Edition" quiz, true/false. Own match-ups and script.
- Pictures (untested): Qwen-Image still -> Wan 2.2 (Space `zerogpu-aoti/wan2-2-fp8da-aoti-faster`, up to a few seconds per clip,
  shared free daily quota), real Pixabay footage for the living animal. Sizes and bite forces need sources; they are estimates ("~").
- Realistic AI footage: check YouTube's rule for altered or synthetic content and set the disclosure when uploading.

## Framing (user, 2026-12-27: "photos are cropped very badly, sometimes the head is missing")
- The whole head must be in view in every shot. Every photo has a hand-read head box in `montage.HEADS`; always draw photos with
  `montage.shot()`, never with a bare `cover()`. A new photo needs a box (`tests/test_framing.py` checks all). Keep numbers off heads.
- Text never covers a head either: quizzes use `montage.shot_below()` (free strips for the claim, name and number;
  true/false: stamp and buttons on the strip below). In a contact sheet
  check both: is the whole head in view, and is it free of text?
- Zoom quizzes start on `at` (a point on the animal, never background) and end on the head. Look at the stills before rendering.

## Monetization (YPP) rules: every new video, Shorts and long (user, 2026-12-31; read from YouTube Help that day)
- Entry from 2027-02-01: 1,000 subscribers + 8,000 watch hours in 365 days (long videos only, Shorts do not count) or 20M Shorts views in
  90 days. Shorts pay only with 10M views in the last 90 days. So **long videos are the realistic way to income**; Shorts bring viewers.
- Reviewers (and automatic systems) look at the whole channel: main theme, most viewed, newest, most watch time, titles/thumbnails/descriptions, About.
- Not allowed: videos that look made with a template or are interchangeable; same situation, same outcome; slideshows or scrolling text without
  real commentary; AI content without own insight; repeated scenes of animals in exaggerated distress or peril; footage stitched without a story.
  Allowed: a fixed intro/outro or a series, if the substance of each video differs. Reused footage needs our own story and commentary.
- Most at risk here: towers (music only, same shape), "Who wins?" fights (same course, same reason), quizzes in large numbers.
- Check before making a video: (1) which one thing does the viewer learn only here? (2) would it still differ from the last five of the format
  with the animal names removed? (3) own angle or conclusion in the script? (4) sources and footage credited? If not: do not make it.
- Google's papers (S-CTS, SAFE, 2026) describe automatic screening for networks of related channels: shared devices/IPs, bursts and synchronized uploads,
  repeated scripts, synthetic patterns. Keep one channel. **We meet the rules, we do not hide from the screening** (no disguising AI use or templates).
- Realistic AI scenes need the "AI use" disclosure when uploading; disclosure does not reduce reach or income.
- Keep proof of the making (scripts, sources, storyboards, git history) for an appeal: 21 days; new application after 30 days, later 90.
  Do not delete public videos during a review.
- User, 2026-12-31: leave the January queue as it is (still testing what gets views); review the channel before applying. Caution: YouTube's
  "Creator integrity" rule forbids gathering engagement on non-compliant content and then deleting or hiding it, and hours/views of deleted or
  private videos do not count. So no mass clean-up at the threshold: after the January evaluation shift new videos to varied formats, and
  go through the channel well before applying (at about 500 subscribers). Weigh each risky video: improve, keep or remove, the user decides.

## YouTube upload
- `wiewint/youtube_upload.py` (YouTube Data API v3, OAuth device flow, plain `requests`).
  Needs `YT_CLIENT_ID` / `YT_CLIENT_SECRET` (OAuth client "TVs and Limited Input devices") as
  environment variables, set by the user in the environment settings; never ask for them in chat.
- `python3 youtube_upload.py auth` (code for google.com/device; refresh token saved in
  `~/.config/whowins/`, outside the repo) → `plan --start 2026-12-14T18:00` → `upload --start ...`.
- `invalid_grant` = link expired (2026-12-30, 7 days after linking): Google ends links of an app in "Testing" after 7 days. The user
  publishes the app (Google Auth Platform > Audience > Publish app), then `auth` again. Scheduled videos still go public meanwhile.
  2026-12-31: "Publish app" is greyed out; user reports say Branding first needs a home page and privacy policy on an own domain (e.g. GitHub
  Pages). Until then: `auth` again every 7 days (the user enters the code).
- Uploads as private + `publishAt` (one per day); state in `out/videos/uploaded.json`.
  Quota: at least 25 uploads in one day worked (2026-12-24), it resets at 09:00 Brussels. Unaudited API projects can only make private videos.
- **Posting rhythm (user, 2026-12-23): one video every 12 hours, all genres mixed**, 2-4 weeks queued, to learn what
  works; then focus on the best formats. `plan|upload --mix --every 12 --start 2026-12-25T06:00` fills the free
  06:00/18:00 slots, alternating formats and keeping World Cup matches in order.
- `python3 youtube_upload.py replace quiz_truth1.mp4 ...` swaps scheduled videos for re-rendered files (same time); the old upload
  stays private without a date (ids in `old` in the state).
- `titles [--dry-run]` gives scheduled videos the title `video_meta` makes (first line of the .txt + #shorts for clips, differences, stories).
- `cleanup [--dry-run]` deletes private uploads that have no publish date and were replaced (never public ones).
- Queue filled through 2027-01-31 (user, 2026-12-27); then compare the formats and keep the best.
- Early slots (first made for stories, now for any named video): `promote --every 12 --start 2026-12-25T06:00 [--dry-run]` gives
  each new story an early slot (>= 48 h between stories) and moves that ranking or fight to the end of the queue.

## Notes
- Voice of all Shorts and documentaries (user, 2026-12-31: "better than the current one"): `voices/narrator_A.wav`, spoken by `speak.py`
  (Qwen3-TTS in its own venv `/root/ttsenv`, not kept between containers; ~5 s of work per second of speech, takes kept in
  `assets/tts/takes/`, checked and timed with Whisper). Designed from a description: never imitate a real person. He speaks more slowly than
  the old voice: `footage_seconds.json` holds how long each scene's footage was checked; longer scenes play it slower. Kokoro still works by name.
  Kokoro lines get estimated word times (`voice.word_times`).
- Blender 5 ignores `keyframe_new_interpolation_type` in scripts: `fight.key()` sets the
  interpolation on each key itself.
- `models.remove_root_motion` strips forward drift from game animations; we place the animals.
- Full quality (1080x1920, 4 samples) is slow on this CPU-only container; previews use `--fast`.
