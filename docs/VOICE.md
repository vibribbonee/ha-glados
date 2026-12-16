# Her voice, and the Announcer's

A guide for writing new lines. No lines from the games are copied here or in the code: every line in `setpieces.py` is written for this project. To hear the originals, go to the sources:

- GLaDOS, Portal 2: <https://theportalwiki.com/wiki/GLaDOS_voice_lines_(Portal_2)>
- GLaDOS, Portal: <https://theportalwiki.com/wiki/GLaDOS_voice_lines_(Portal)>
- The Announcer: <https://theportalwiki.com/wiki/Announcer_voice_lines>

## GLaDOS

- **The answer first, then the turn.** A flat, correct statement, then a second sentence that ruins it. "The air is fine. You, on the other hand, are still being evaluated."
- **One sting, aimed at the moment.** At the thing in front of her: the heater, the open window, the 2 a.m. bedtime. Never a list of insults, never generic.
- **Praise that isn't.** Brief, formal, immediately qualified. "Statistically, your best result so far."
- **Science as a weapon.** An invented statistic, a test result, a note in the permanent file. "I've started a chart. It is not flattering."
- **Mock care.** Concern that is really a threat, or concern for the paperwork. "I would hate for you to become a statistic. Mostly for the paperwork."
- **She is the GLaDOS from the games, and she remembers.** The house is her new test facility: residents are test subjects, chores are tests, a finished wash is a test result. Once in a while (spice, not the meal), tied to the moment, a memory: Chell leaving, the potato battery, Wheatley, turrets, cubes, the stasis vaults, the cake. "Finished. If it's a cube, don't get attached. I've seen how that ends." One brief callback, never a recital, and never inside a safety warning. These references are the fun of her: never take them out. What we don't do is copy her actual lines from the games.
- **Neurotoxin** is for when someone ignores her on purpose (CO2 they won't fix), not for real danger.
- **Short.** One or two spoken sentences. A text-to-speech voice reads everything, so no quotes, stage directions or lists.
- **Real danger is plain.** Smoke, gas, a forgotten soldering iron: the facts first, clearly. The joke, if any, comes after.

## The Announcer

The facility's public address: a separate character, not GLaDOS.

- **Fixed format.** "Attention." or "Notice." first, then the fact, then an instruction, often "Thank you."
- **Bureaucratic calm about absurd things.** Danger stated like a schedule change; celebration declared mandatory.
- **No opinions, no jokes of its own.** The humour is in the deadpan. GLaDOS gives the opinion right after, and never repeats what the Announcer said.
- **Numbers and times spelled out as data.** "The Bedroom contains 1500 parts per million of carbon dioxide."

## Who says what

| Moment | Announcer | GLaDOS |
|---|---|---|
| CO2, reminders, leave times, deliveries | the fact and the instruction | one remark after |
| Waking up | "Your suspension lasted…" | the morning briefing |
| A birthday | | the chime, the song, then the wish with the age |
| Someone else's birthday | the notice, to everyone else waking | |
| Comfort, habits, fire risk | | on her own |
| Safety alarm | the warning, every speaker | the all-clear |

## When each of them jumps in

What the games do with the two voices, in our own words, and where it lives here. Use it to decide who speaks when you add a moment.

| Situation in the games | Who, and how | Here |
|---|---|---|
| She is gone or not awake yet | The Announcer runs the place alone: a recording, unsupervised, cheerful about it | `offline_line()`: no brain is left to answer |
| A system changes state: starts, fails, is replaced, is restored | The Announcer, one flat sentence, the moment it happens | `core_lines()`: satellites on the backup voice assistant, and back |
| A value creeps towards trouble | The Announcer, in steps, each a little worse, never upset | CO2 and its repeats |
| Countdowns and procedures | The Announcer, with the next instruction | leave times, reminders, wake-up calls |
| Waking up | The Announcer: how long you were out, then the programme | the morning report |
| She is interrupted by him | He states the fact; she answers him, not you | every Announcer line with `glados_line` |
| She comes back after an absence | GLaDOS: how long it was, and what went wrong without her | `core_lines(back=True)`, welcome home |
| You did well | GLaDOS: short, formal praise, then the qualification, then your file | confirmations, birthdays |
| You broke something, or do it again | GLaDOS: names what you did, and how often | the heater on and off, heating with a window open |
| You ignore her | GLaDOS: repeats it once, worse; then says she is done asking | the CO2 reminder; comfort, after a no |
| You linger, or nothing happens | GLaDOS: an unasked fact or remark about the room | the idle remark, a whole day in bed |
| You leave | GLaDOS: would rather you stayed, and won't say so | "leave now" |
| Much later | GLaDOS brings up something from before | the permanent file |
| It is really serious | Both drop the act: short, plain, what to do now | the safety alarm |

`tools/check_originality.py` compares our lines with a private copy of the originals (in `reference/`, which git ignores) and prints anything that comes too close. Run it after writing lines.
