# To do

Where things stand, and what is next, in order. Read [`AGENTS.md`](../AGENTS.md) first.
Longer-term ideas live in [`ROADMAP.md`](ROADMAP.md). Update this file when you finish or
start something.

## Status (version 0.41.0)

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


## Module ideas

Done: recipes (0.41.0), bed warmer, guests, appliances, welcome light; in 0.40.0: routines, bins, energy, doorbell, vacuum, car, weather warnings, receipt
printer, pets, buses, focus, music, plants. Next ones:

- **Birthdays and person profiles** as modules, through two new hooks: `profile` (a
  module answers "what are this person's pronouns, bedroom, bedtime") and `morning` (a
  module adds to someone's greeting: the birthday song).
- **Gaming** (Steam, PlayStation, Nintendo, VR headsets: quiet in that room while in VR),
  **Computer** (a PC left on at bedtime, "shut down my PC"), **Shopping** (store tags print
  the list), **Toothbrush** (Oral-B), **Network** (speed, outages, AdGuard pause),
  **Messaging** (Telegram, Discord), **Photos** (photo of the day on displays), **Light
  signals** (a lamp pulses when she must stay quiet).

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
