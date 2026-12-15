# To do

Where things stand, and what is next, in order. Read [`AGENTS.md`](../AGENTS.md) first.
Longer-term ideas live in [`ROADMAP.md`](ROADMAP.md). Update this file when you finish or
start something.

## Status (version 0.31.0)

Working and tested: the morning report (one a day, triggered by getting up, an alarm, or
the first light), bedtime nudges and last call, sleep log and sensor, the night's air in
the morning report, reminders (with or without a to-do list), leave times, calendar
events, CO2 and window warnings, heating off with a window open, safety alarms, fire
risks, a house left on, welcome home and welcome light, ducking, satellite volume through
the day, quiet while someone sleeps, the Announcer, Character (GLaDOS, plain, custom),
her tools (weather, search, news, media, music, find and ring, labels, alarms, calendar,
volume, broadcast, …), the brain set-up at install, backup chat agents and the offline
fallback, satellites moved to a working voice assistant when part of theirs is down (and the
Announcer reporting it), device health pushes, the bed sensor falling back to the phone,
the household diary and remarks, things left open, airing by the weather, batteries,
thirsty plants, learned habits (on entry, at a time, after the phone's charger), patience
with ignored remarks, other characters, language and units of any household.

A full simulated year (`tests/test_a_year.py`) runs clean.

## Next

1. **Live checks.** One good morning a day, said to the end on an Echo; no heater remarks
   while a heater cycles by itself with the window open; a satellite moved to the backup
   voice assistant while the Ollama/Whisper/Piper computer is off, and back after.
2. **Away shutdown per room owner.** Heaters and fans can go off before the rest when
   nobody is home. Wanted too: a room whose occupant is away and whose presence sensor is
   clear, while others are home.
3. **Her brain down, her voice up.** The Announcer reports the central core offline when
   satellites move to the backup voice assistant; not yet when only the chat agent is down
   (he answers the request, but doesn't report it, or her return).

## After that

- **More sequences:** "after X you always do Y" beyond the phone's charger (leaving
  the house, a TV going off), learned the same way and asked once.
- **Plant lines per plant kind:** a cactus that needs nothing, a fern that needs a lot.

- **On a call:** a phone or VoIP call-state sensor pauses the music in that room and keeps
  her quiet; resume after.
- **Learned rhythm:** usual leave and return times per person per weekday, kept in her
  memory, offered as leave reminders without setting anything.
- **Calling someone:** "tell Sam dinner's ready": she asks them whether they're coming and
  tells the caller the answer.
- **Modules inside GLaDOS** (`ROADMAP.md`): trains moves in first; parcels, 3D printer,
  pets (a tag's last room, the last walk), focus timer.
- **Her panel:** a sidebar page with what she said and why she stayed quiet, sleep logs,
  people, settings and a module store; an original test-facility look (no Aperture
  assets).

## Known limits

- Gemini's default safety filter can refuse her sarcasm (`FinishReason.SAFETY`), and the
  request then goes to the next brain. Setting "Content that is rude, disrespectful, or
  profane" to "Block few" in the Gemini agent's settings fixes it.

- The store sometimes needs "Refresh information" before it offers a new release.
- A false wake-up on a voice satellite can still reach her; she asks before ringing
  anything, but other harmless actions may run. Wake-word sensitivity is the
  satellite's own setting.
