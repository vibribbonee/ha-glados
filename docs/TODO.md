# To do

Where things stand, and what is next, in order. Read [`AGENTS.md`](../AGENTS.md) first.
Longer-term ideas live in [`ROADMAP.md`](ROADMAP.md). Update this file when you finish or
start something.

## Status (version 0.39.0)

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
with ignored remarks, other characters, language and units of any household, an empty
bedroom switched off while its owner is out, the Announcer reporting her chat agent down, the usual leave and return times per weekday, her page in the sidebar, modules (trains, parcels), quiet during a call, plants by kind, "tell Sam …" with the answer brought back, the warm-up offer before someone is back, her settings on her page, the module marketplace and your own modules; nothing built in (trains, parcels and the label printer are marketplace modules).

A full simulated year (`tests/test_a_year.py`) runs clean.

## Next

1. **Live checks.** One good morning a day, said to the end on an Echo; no heater remarks
   while a heater cycles by itself with the window open; a satellite moved to the backup
   voice assistant while the Ollama/Whisper/Piper computer is off, and back after.


## Module ideas

For glados-modules. Each: found by itself, optional, its settings on her page.

- **Routines:** pick a script, scene or automation on her page and give it a few
  phrases ("movie time", "we're leaving"); she runs it, and suggests new ones from
  the habits she learned. Also: "after she says the post came, run …".
- **Bins:** "the paper bin goes out tonight", from Waste Collection Schedule or a
  calendar.
- **Energy prices and solar:** the cheap hours for the dishwasher and the car; "now's
  a good time to run the washer".
- **Doorbell:** who is at the door, from the camera with an image-capable agent; said
  in the rooms where people are.
- **Vacuum:** "start cleaning when we've all left"; what got stuck.
- **Car:** charge level, locked or not, "is the car charged for tomorrow?".
- **Weather warnings:** official warnings (Meteoalarm and others) said plainly, first.
- **Receipt printer** (ha-epson-receipt-printer): the morning briefing or a to-do list
  on paper.
- **Pets:** feeder and litter box; "has the cat been fed?".
- **Buses and trams:** like trains, for any public transport sensor.
- **Focus timer:** "25 minutes of focus", with quiet in that room meanwhile.

Settings that could move into modules, so her core stays small: **music** (needs Music
Assistant), **plants**, **birthday song**. Keep in her core what any house has: people,
rooms, phones, lights, air, safety, calendar.

## After that

- **Dinner reminders for the cook,** from the return times.
- **More sequences:** "after X you always do Y" beyond the phone's charger (leaving
  the house, a TV going off), learned the same way and asked once.

- **More modules:** 3D printer moved out of core, pets (a tag's last room, the last walk), focus timer, buses.
- **Recipes:** no-code modules made on her page ("when the washer's power drops, say it
in the kitchen"), shared by copy and paste.
- **More marketplace modules** in glados-modules: see "Module ideas" below.

## Known limits

- Gemini's default safety filter can refuse her sarcasm (`FinishReason.SAFETY`), and the
  request then goes to the next brain. Setting "Content that is rude, disrespectful, or
  profane" to "Block few" in the Gemini agent's settings fixes it.

- The store sometimes needs "Refresh information" before it offers a new release.
- A false wake-up on a voice satellite can still reach her; she asks before ringing
  anything, but other harmless actions may run. Wake-word sensitivity is the
  satellite's own setting.
