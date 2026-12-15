# Roadmap

What GLaDOS should do next, in order. Every item works for any number of rooms, people and devices, finds things by area, label and device class, and needs no helpers.

## Core

- [x] **Sleep coach** (0.12.0). A sleep log per person from what she already sees (phone on the charger, bed sensor, the morning greeting). Bedtime nudges aim 15 minutes earlier than the recent average, never earlier than the real target (alarm minus sleep goal), so a 2 a.m. habit walks back instead of being ignored. The morning greeting says last night and this week.
- [x] **Bed sensor offline: fall back** (0.30.0). When a bed sensor is unavailable (an ESPHome board dropping off Wi-Fi), "in bed" falls back to the phone on its wireless charger and the room being dark, instead of reading "unavailable" as "up". Mentioned once, like any device that keeps dropping off.
- [x] **Device health** (0.30.0). A safety sensor (smoke, gas, leak) or a voice satellite offline for a while: a push. A sensor frozen on one value for days counts as broken (a dead thermometer looked fine for 11 months). A device that keeps dropping off the network: mentioned once.
- [x] **Learned rhythm** (0.33.0, leave times; return times still to do). Usual leave and return times per weekday, kept in her own memory (the recorder forgets after 10 days), offered as leave reminders without setting anything.
- [x] **Night-air report.** CO2 during the night in the morning greeting; a push when she cannot speak.
- [ ] **On a call.** A phone or VoIP call-state sensor: pause the music in that room, keep quiet, resume after.
- [x] **Her volume through the day** (0.19.0). Satellite speakers at a night volume, the day volume back in the morning.
- [x] **Fire risk: switch off** (0.19.0). Per device: warn then switch off, warn only, or switch straight off.
- [x] **Heating the outdoors: switch off** (0.19.0). Option to switch the heater or AC off when a window opens, not only remark.
- [x] **Welcome light** (0.19.0). A light labelled `glados_welcome` goes on dim and warm when someone comes home in the dark.
- [x] **Away shutdown** (0.19.0). After the "left on" push, optionally switch `glados_left_on` things off herself after a while.
- [ ] **Calling someone.** "Tell Sam dinner's ready": she asks whether they're coming and tells the caller the answer.

- [x] **Things left open, batteries, plants** (0.31.0). Fridge, outside doors, garage, rain on an open window; batteries twice at most; thirsty plants.
- [x] **Learning** (0.31.0). Habits on entering a room, at a time, and after the phone's charger; asked once, a no remembered, changeable by voice.
- [x] **Any household** (0.31.0). Fahrenheit, 12-hour clocks, other weekends, other languages, solemn days and children, other characters.

## Modules

Features that read another integration (trains, parcels, a 3D printer) become **modules inside GLaDOS**, not separate downloads: one install, a Modules section in her settings, each module offered only when its integration is there, with its own settings page. They only read other integrations' entities, so bundling them costs a home without them nothing. The add-on interface (docs/ADDONS.md) stays for third-party add-ons; GLaDOS trains moves in as the first module.


- [x] **Trains** (GLaDOS trains add-on for now; to become a module): next train, reminders, replacement buses in the briefing.
- [ ] **Buses** in the trains add-on (bus departure sensors).
- [ ] **Parcels**: PostNL, DHL, Vinted Go. Where it is, the delivery window.
- [ ] **3D printer**: moved out of core. Bed cooled, collect your print; pause at a layer; idle.
- [ ] **Printing**: shopping list, notes, certificates on a receipt or label printer.
- [ ] **Find My**: ring keys or a phone.
- [ ] **Pets**: a pet's tag. Last walk, "he hasn't been out since six".
- [ ] **Music Assistant**: music by voice, party volume.
- [ ] **Focus timer**: quiet during a focus session.

## Her panel

A GLaDOS panel in the Home Assistant sidebar, after modules:

- What she said, and why she stayed quiet; the sleep log per person; people; her settings.
- A module store: the built-in modules, switched on and set up there, and a list of third-party add-ons. Those are installed through HACS, never downloaded by GLaDOS herself: HACS already handles downloads, updates and trust.
- The look: a clinical test-facility feel (white, thin grey rules, signage-style pictograms, numbered "chamber" headers, one orange and one blue accent), with our own pictograms and wording. No Aperture name or logo, no game art, icons, sounds or fonts: those are Valve's.

## Done recently

- Calendar events before they start, tomorrow at bedtime, birthdays with the Announcer and the age (0.14.0).
- Only speak where someone surely is (0.13.0).
- Safety alarm, fire risks with their own limits, left on when nobody's home, 3D printers (0.11.0).
- Music goes down while a satellite listens or speaks (0.11.1).
- Habits: the heater on again and again, a whole day in bed (0.10.0).
