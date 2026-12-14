# To do

Where things stand, and what is next, in order. Read [`AGENTS.md`](../AGENTS.md) first.
Longer-term ideas live in [`ROADMAP.md`](ROADMAP.md). Update this file when you finish or
start something.

## Status (version 0.29.1)

Working and tested: the morning report (one a day, triggered by getting up, an alarm, or
the first light), bedtime nudges and last call, sleep log and sensor, the night's air in
the morning report, reminders (with or without a to-do list), leave times, calendar
events, CO2 and window warnings, heating off with a window open, safety alarms, fire
risks, a house left on, welcome home and welcome light, ducking, satellite volume through
the day, quiet while someone sleeps, the Announcer, Character (GLaDOS, plain, custom),
her tools (weather, search, news, media, music, find and ring, labels, alarms, calendar,
volume, broadcast, …), the brain set-up at install, backup chat agents and the offline
fallback, satellites moved to a working voice assistant when part of theirs is down.

A full simulated year (`tests/test_a_year.py`) runs clean.

## Next

1. **Live checks.** One good morning a day, said to the end on an Echo; no heater remarks
   while a heater cycles by itself with the window open; a satellite moved to the backup
   voice assistant while the Ollama/Whisper/Piper computer is off, and back after.
2. **Away shutdown in two steps.** Today: switch `glados_left_on` things and lights off a
   while after the "you left something on" push, when nobody is home. Wanted: comfort
   devices first (heaters, AC, a blanket), lights and screens later; and per room owner
   (a room's occupant away, its presence sensor clear), not only "nobody home".
3. **Bed sensor offline: fall back.** When a bed sensor is unavailable, "in bed" falls back
   to the phone on its wireless charger and the room being dark.
4. **Device health.** A safety sensor or voice satellite offline for a while: a push. A
   sensor stuck on one value for days counts as broken. A device that keeps dropping off:
   mentioned once.

## After that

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
