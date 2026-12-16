# Working on GLaDOS (for AI assistants and new contributors)

GLaDOS is a Home Assistant custom integration (`custom_components/glados`): a sarcastic,
genuinely helpful voice assistant with a polite facility Announcer. She speaks up on her
own (mornings, bedtime, air, reminders, safety), gives any chat agent her own tools, and
cleans every reply for text-to-speech. Installed through HACS / the Home Assistant store,
which follow GitHub releases.

Start here, in this order:

1. This file: the rules and the workflow.
2. [`docs/TODO.md`](docs/TODO.md): where things stand and what is next.
3. [`docs/ROADMAP.md`](docs/ROADMAP.md): the longer list, by area.
4. [`docs/VOICE.md`](docs/VOICE.md) before writing any line she or the Announcer says.
5. [`CHANGELOG.md`](CHANGELOG.md): what changed and why, newest first.

## The rules

- **Any household.** Every feature works for any number of rooms, people and devices, and
  finds things by area, label and device class, never by a hard-coded entity id. A shared
  bedroom, a housemate on another rhythm, a home with no speakers or no calendar: all
  must work. Owner-aware: a person's own phone, alarm, calendar and room.
- **Nothing depends on anything.** Every integration she reads (Music Assistant, a label
  Bermuda room tracking, person profiles, a search agent) is optional. Missing
  means the feature quietly isn't offered, never an error. `tests/test_bare_house.py`
  runs every feature and tool in an empty Home Assistant.
- **Tweakable.** Behaviour that a household might want differently is a setting
  (`const.py` DEFAULTS, `config_flow.py` SECTIONS, `translations/en.json`), with a
  sensible default.
- **No helpers to create.** She makes her own entities (numbers, selects, sensors,
  switches) and her own labels (`labels.py`).
- **She is the real GLaDOS.** She is the character from the Portal games, living on in a
  house: Aperture Science, the Enrichment Center, test chambers, Chell, cake, neurotoxin,
  her time as a potato. References and reminiscing about the games are the point; never
  take them out. What we never copy is Valve's actual dialogue, logos or other assets:
  every line is our own, in her voice. `docs/VOICE.md` describes the style and links
  the originals for reference.
- **Privacy.** Nothing about the maintainer's own house (addresses, entity ids, people)
  goes into this public repository.
- **Safety first, plainly.** Smoke, gas, a forgotten soldering iron: the facts first, the
  joke after, if at all. She never rings a phone or switches something on from a single
  possibly misheard sentence without a clear request.

## How it is built

- `__init__.py` sets everything up; `heartbeat.py` runs each feature's tick every 30 s,
  each isolated (one failing never stops the others), and only one heartbeat ever runs.
- `announce.py` is the only way she speaks unprompted: room choice, the quiet rules
  (sleep, in bed, dark bedroom, video, schedule, Do Not Disturb, someone asleep
  elsewhere for optional `chatter`), the chimes around each speaker's turn, the
  Announcer voice, character rewriting.
- `rooms.py` `describe()` builds a `RoomContext` (people, presence, in bed, dark, CO2,
  temperature, windows, heaters, satellites) that most features read.
- `llm_api.py` + `tools_more.py`: her tools for the chat
  agent. A tool returns plain data (never instructions the model might read aloud);
  what to do with it goes in the tool's description.
- `lookup.py`: the devices in the room she's spoken to (in her instructions), a search
  for the rest of the house, and her optional device control.
- `memory.py`: her persistent key/value memory. Keys with a `TRANSIENT` prefix are pruned
  after 14 days.
- One module per feature: `morning.py`, `bedtime.py`, `air.py`, `reminders.py`,
  `departures.py`, `safety.py`, `character.py`, `welcome.py`, `events.py`, `ducking.py`,
  `volume.py`, `find.py`, … Each starts with a docstring saying what it does and why.
- `setpieces.py`: every fixed line, in pools that are worked through before repeating.
- `modules/`: no built-in modules. `modules/local.py` loads modules from
  `/config/glados_modules/`, `modules/market.py` installs them from GitHub repositories
  (the default list is `modules.json`; the first modules are in the separate
  glados-modules repository), `modules/moved.py` points houses that used one of the
  former built-ins (trains, parcels, label printer) to the marketplace. Anything that
  depends on what a house happens to have belongs in a module, not in her core.
  `panel.py` and `frontend/glados-panel.js`: her page in the sidebar, with her settings
  (the same list as Configure).
- Modules and add-ons (other integrations extending her) use the interface in
  `docs/ADDONS.md`, which also says how to write one.

## Workflow

```bash
python -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest -q                 # the suite, about a minute
.venv/bin/ruff check --select F,E9 custom_components tests
GLADOS_YEAR=365 GLADOS_YEAR_REPORT=/tmp/year.txt .venv/bin/python -m pytest -q tests/test_a_year.py
```

The last one simulates a whole year in a test house (seasons, daylight saving, workdays,
weekends, a holiday away, a housemate, CO2 and windows, holidays and a birthday, random
restarts) and checks every day for what a resident would notice: a greeting missed or
doubled, talk in the night, repeats within the hour, wrong "tomorrow". About 20 minutes;
the report lists everything said and every time she stayed quiet, with the reason.

Releasing:

1. Every test passes (never release with a failure).
2. Bump `version` in `custom_components/glados/manifest.json`.
3. Add a section at the top of `CHANGELOG.md`: what a user notices, in plain words.
4. Commit, push to `main`, and create a GitHub release `vX.Y.Z` with the same notes. The
   store/HACS picks up releases (its "Refresh information" menu item makes it look now).

## Style of the code and the docs

Plain, short sentences in docstrings, settings and changelog. Say what a feature does
for the person in the house, then how. Comments explain why, not what.
