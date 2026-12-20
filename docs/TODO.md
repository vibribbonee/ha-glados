# To do

Where things stand, and what is next, in order. Read [`AGENTS.md`](../AGENTS.md) first.
Longer-term ideas live in [`ROADMAP.md`](ROADMAP.md). Update this file when you finish or
start something.

## Status (version 0.45.1)

Working and tested: the morning report (one a day, triggered by getting up, an alarm, or
the first light), bedtime nudges and last call, sleep log and sensor, the night's air in
the morning report, reminders (with or without a to-do list), leave times, calendar
events, CO2 and window warnings, heating off with a window open, safety alarms, fire
risks, a house left on, welcome home and welcome light, ducking, satellite volume through
the day, quiet while someone sleeps, the Announcer, Character (GLaDOS, plain, custom),
her tools (weather, search, news, media, find and ring, alarms, calendar,
volume, broadcast, …), the brain set-up at install, backup chat agents and the offline
fallback, satellites moved to a working voice assistant when part of theirs is down (and the
Announcer reporting it), device health pushes, the bed sensor falling back to the phone,
the household diary and remarks, things left open, airing by the weather, batteries,
learned habits (on entry, at a time, after the phone's charger), patience
with ignored remarks, other characters, language and units of any household, an empty
bedroom switched off while its owner is out, the Announcer reporting her chat agent down, the usual leave and return times per weekday, her page in the sidebar, modules (trains, parcels), quiet during a call, plants by kind, "tell Sam …" with the answer brought back, the warm-up offer before someone is back, her settings on her page, the module marketplace and your own modules; nothing built in: eighteen marketplace modules (trains, buses, parcels, letterbox, bins, weather warnings, energy, car, vacuum, doorbell, pets, routines, focus, music, plants, label, receipt and 3D printers), each with its own screen, settings and icon; the modules repository added by default; bed warmers apart from room heaters.

A full simulated year (`tests/test_a_year.py`) runs clean.

## Next

1. **Live checks.** One good morning a day, said to the end on an Echo; no heater remarks
   while a heater cycles by itself with the window open; a satellite moved to the backup
   voice assistant while the Ollama/Whisper/Piper computer is off, and back after.
2. **Modules show what they found.** On a module's screen: "Found: Filament Dryer, P1S
   status", with the picker right there to correct it.
3. **How much a module matters, per module.** One standard setting on every module (quiet,
   normal, important), handled by her core, instead of each module deciding.
4. **One way to offer a button.** A core helper for "push to the phone with a button" (bed
   warmer, 3D printer, recipes each have their own copy), that also works when someone is
   home without a phone.
5. **Bed warmer uses the bed sensor:** off once someone has been in bed for a while,
   instead of only a timer.
6. **Asleep without a bed sensor or charger:** more signals for "still asleep": the
   phone's screen and interactive sensors, motion in the bedroom. Today a house without
   a bed sensor relies on the phone on its charger and a dark bedroom.

## Now, in this order (agreed 2026-12-16; then a full sweep of both repositories)

Done in 0.46.0–0.50.0: 1 to 14 (7 is the Shopping core; 14 covers the weather's firsts, a guest arriving is still open, best in the Guests core). Next: 15, the project itself, then the full sweep.

1. **Restarts keep their state.** A running focus timer, lights already on at start (the
   first-light greeting), pending greetings: stored and picked up after a restart.
2. **Legacy goes.** Switches and entities of removed or renamed add-ons/modules
   (`switch.glados_add_on_*`, a module's switch after it is removed) are cleaned up.
3. **Two personas.** Her personality setting off while the chat agent has its own GLaDOS
   prompt: she notices, and offers one tidy setup (a repair).
4. **Leaving checks.** At the door: a window open, a heater on, keys or wallet tags still
   inside (from any room tracking), said once, plainly.
5. **Asleep without a bed sensor** (Next 6).
6. **Remembering the day.** "Did I take my pills?", "did the bins go out?", "when was the
   dog fed?": answered from what she noticed and what was said to her.
7. **Shopping when it's useful.** Near a shop with items on a list (Household Shopping or
   any to-do list): one push.
8. **"Why didn't you say anything?"** By voice and on every Activity entry: the reason she
   stayed quiet or did something.
9. **A real permanent file.** Incidents written to her permanent file (heater fiddling,
   3 a.m. bedtimes, CO2 ignored), brought up weeks later as running gags.
10. **Weekly test results.** On Sunday: sleep, air, chores, punctuality as a chamber report.
11. **Dates that matter to her.** Portal's release (10 October) and Portal 2's (19 April)
    as her anniversaries; the day she came online in this house.
12. **Moods that last.** Yesterday's grudge colours today a little.
13. **"Test me."** A spoken quiz or riddle she runs like a test chamber, for kids and guests.
14. **Announcer moments** for real events: a guest arriving, the first frost.
15. **The project itself** (below), then the full sweep.

## The project itself

1. **A stable interface for modules.** Everything a module may use re-exported from
   `addon.py` and documented; a test that fails when a module imports anything else
   (today some reach into `people`, `registry`, even `llm_api._here`).
2. **Memory per feature:** `memory.scope("printer3d")` with its own pruning, so modules
   can't collide with each other or with her flat keys.
3. **CI and releases:** both repos run their tests on every push (`.github/workflows/tests.yml`;
   the modules inside a ha-glados checkout, as `test.sh` does). Still open: ruff (about 500
   findings under the current settings, mostly import order and string joins), the year
   weekly instead of per push, releases with notes from the changelog, a check that a
   changed module has a version bump, a fixture that always unloads her after a test.
4. **Preview on your own house:** the year simulation run against the real entities and
   settings: "what she'd say this week" before turning something on.
5. **"Why did she / why didn't she"** on every Activity entry, and in diagnostics.
6. **Split the big files:** `llm_api.py` into a `tools/` package; `setpieces.py` into data
   files per feature (the way to character packs and other languages).
7. **Her page in Lit** (Home Assistant ships it): components per tab instead of HTML
   strings rebuilt on every change.
8. **Speed on a big house:** the room view cached per heartbeat; indexes by device class
   and area instead of scanning every state.
9. **Settings:** the important ones first, an Advanced fold for the rest; a first-run
   guide (who lives here, which speakers where, a test announcement).
10. Smaller: `spoken_name` in her core too; Marketplace updates show what changed; a
    "what she sends to the model" view; a template repository for module writers.

## Modules: improvements

- **Find by type, not by name.** Feeder, letterbox, dryer detection still falls back on
  words in names. Prefer device class, the integration, and `spoken_name`; names last.
- **Modules that know about each other:** Appliances + Energy ("start the dishwasher at
  14:00, cheapest then"); Bins + Weather warnings (storm: put the bin out in the
  morning); Label printer + 3D printer ("PLA, dried 16 Dec"); Music + Person profiles
  (favourite artists); Guests + Screens (the guest WiFi QR on a display).
- **Her voice in more modules:** letterbox, pets and bins only speak as the Announcer; a
  GLaDOS remark now and then, from pools that don't repeat.
- **Parcels:** read a deliveries calendar (PostNL makes one), not only tracking sensors.
- **Pets:** a pet's tracker tag ("is the dog home?"), and the pet in Find.
- **Focus:** pick up an existing work or pomodoro timer, not only her own.
- **Appliances:** "the washing has been sitting there for two hours", once.
- **Trains and buses:** one public transport core underneath, two faces.
- **Check the `uses` lists** against the real integrations' domains (some, like Vinted
  Go, Dreame and Parcel, were filled in from memory).


## Module ideas

Done: person profiles, printer plug and filament dryer (0.42.0); recipes (0.41.0), bed warmer, guests, appliances, welcome light; in 0.40.0: routines, bins, energy, doorbell, vacuum, car, weather warnings, receipt
printer, pets, buses, focus, music, plants. Next ones:

- Profiles: her core reads them from the person entity or from any module (`profile`
  hook, 0.42.0); she depends on no profile integration. Birthdays follow from profiles.
- **Gaming** (Steam, PlayStation, Nintendo, VR headsets: quiet in that room while in VR),
  **Computer** (a PC left on at bedtime, "shut down my PC"), **Shopping** (store tags print
  the list), **Toothbrush** (Oral-B), **Network** (speed, outages, AdGuard pause),
  **Messaging** (Telegram, Discord), **Photos** (photo of the day on displays), **Light
  signals** (a lamp pulses when she must stay quiet).
- **Screens** (View Assist displays, a TV): the doorbell camera when it rings, the timer,
  the shopping list, a print's cover image. **Light signals** onto matrix and LED
  displays. **Gaming** also: "is Yari online?", a console's bedtime alarm in her bedtime.
  **Scale** (Bodymiscale): a weekly trend in the morning, off by default.
- **From the maintainer's own integrations:** **Family control** (screen time and
  bedtimes for the kids' devices, said in her voice), **Desk phone** (Yealink: "the
  office phone is ringing", quiet during a call), **Party** (Music Assistant party: music,
  lights, the guest WiFi QR, her remarks kept out), **TV** (pause the film for the
  doorbell, eye comfort at night, the camera on the TV).
- **What many houses have:** **Garden** (skip the sprinklers before rain, frost for plants
  outside, good drying weather), **Security** (an alarm panel such as Alarmo: arming
  offered with a button when everyone has left, never disarmed by voice), **Locks** ("did
  I lock the front door?", unlocked at bedtime offered as a button; never unlocked by
  voice), **Covers** (close on hot afternoons, open with the sunrise on workdays),
  **Kitchen** (the fridge or freezer door left open, a warm freezer, the coffee machine
  left on), **Medicine** ("did you take your pills?", private to that person), **Baby**
  (crying on the monitor: quiet in the nursery, a message to the parent at home), **Away**
  (lights as if someone's home, a summary when back), **Commute** (travel time,
  "traffic is bad, leave ten minutes early"), **Outdoors** (pollen, UV, outdoor air when it
  matters), **Chores** (whose turn it is), **Water** (usage, a dripping tap at night).
  First: Family control, Locks, Covers, Commute.
- **Out of core, maybe:** news and web search (they need a source or search agent), and
  the characters (butler, ship's computer, plain) as installable packs that others can
  write. Characters are the biggest: their lines are woven through her setpieces.

Keep in her core what any house has: people, rooms, phones, lights, air, safety,
calendar, the Announcer.

## After that

- **Dinner reminders for the cook,** from the return times.
- **More sequences:** "after X you always do Y" beyond the phone's charger (leaving
  the house, a TV going off), learned the same way and asked once.

- **More marketplace modules** in glados-modules: see "Module ideas" below.

## Known limits

- Gemini's default safety filter can refuse her sarcasm (`FinishReason.SAFETY`), and the
  request then goes to the next brain. Setting "Content that is rude, disrespectful, or
  profane" to "Block few" in the Gemini agent's settings fixes it.

- The store sometimes needs "Refresh information" before it offers a new release.
- A false wake-up on a voice satellite can still reach her; she asks before ringing
  anything, but other harmless actions may run. Wake-word sensitivity is the
  satellite's own setting.
