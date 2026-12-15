"""The other characters: their own fixed lines and their own way of talking.

GLaDOS's lines live in setpieces.py. Somebody who would rather have a calm ship's
computer, a butler, or no character at all gets lines written for that, not hers
toned down by a language model. So the important moments are instant, and right,
even when every chat agent is off.

Each pool has the same key as the one in setpieces.py it stands in for, and may use
the same fields. PLAIN has every key: it is also what a character falls back to
for a moment it has no line of its own for. Keys starting with "a." are the
Announcer's: without GLaDOS there is no test facility, so he is simply polite.

All of it is original. The ship's computer is an old idea (calm, courteous,
always watching); it quotes no film and has no film's name.
"""

from __future__ import annotations

PLAIN: dict[str, tuple[str, ...]] = {
    # The Announcer, without the test facility
    "a.co2.critical": (
        "Attention. Carbon dioxide in the {room} is at {ppm} parts per million. That is high. "
        "Please let in some fresh air.",),
    "a.co2.stale": (
        "Notice. The air in the {room} is getting stale, at {ppm} parts per million. Some fresh "
        "air would help.",),
    "a.co2.fine": ("The air in the {room} is fine, at {ppm} parts per million.",),
    "a.co2.reminder": (
        "Reminder. The {room} is still at {ppm} parts per million of carbon dioxide. Please let "
        "in some fresh air.",),
    "a.window.open": (
        "Notice. The {window}{where} has been open for {minutes} minutes, and it is {out} "
        "outside. Please close it if you are done airing.",),
    "a.window.fresh": (
        "The air{where} is fresh again. It is {out} outside, so the window can be closed.",),
    "a.window.empty": (
        "Notice. The {window}{where} has been open for {minutes} minutes, and nobody is there. "
        "It is {out} outside.",),
    "a.wake.0": ("Good morning. It is {time}. Time to get up.",),
    "a.wake.1": ("This is your second wake-up call. It is time to get up.",),
    "a.wake.2": ("This is the last wake-up call. Please get up now.",),
    "a.alarm": ("Attention. It is {time}. Alarm: {label}.",),
    "a.birthday_opening": ("Attention. Today is {name}'s birthday.",),
    "a.birthday_notice": ("Notice. Today is {name}'s birthday. Do congratulate {them}.",),
    "a.slept": ("You slept for {slept}.",),
    "a.slept_named": ("{name}, you slept for {slept}.",),
    "a.proceed": ("Have a good day.",),
    "a.nothing_today": ("There is nothing on the calendar today.",),
    "a.late": ("It is getting late. A good moment to turn the lights down.",),
    "a.move": ("Notice. You have been in the {room} for {hours} hours. A short walk would do you good.",),
    "a.cold": ("Notice. It is {out} degrees outside. A warm coat is a good idea.",),
    "a.hot": ("Notice. It is {out} degrees outside. Drink water, and stay in the shade where you can.",),
    "a.core_away": ("Notice. The main voice assistant is offline. A backup has taken over.",),
    "a.core_back": ("Notice. The main voice assistant is back, after {gone}.",),
    "a.offline": (
        "The assistant cannot be reached right now. Lights, timers and the time still work.",),
    "a.appliance": ("Notice. The {name} is done, after {took}.",),
    # The character
    "co2.critical": ("It's worth doing now. You'll think more clearly.",),
    "co2.stale": ("A few minutes is enough.",),
    "co2.fine": ("Nothing to do.",),
    "co2.reminder": ("Even a small opening helps.",),
    "alone.critical": (
        "The {room} is at {ppm} parts per million of carbon dioxide. That's high. Please let in "
        "some fresh air.",),
    "alone.stale": (
        "The air in the {room} is getting stale, {ppm} parts per million. Some fresh air would help.",),
    "alone.fine": ("The air in the {room} is fine, {ppm} parts per million.",),
    "alone.reminder": (
        "The {room} is still at {ppm} parts per million. Please let in some fresh air.",),
    "window.open": ("It keeps the warmth in.",),
    "window.fresh": ("Thanks for airing the room.",),
    "window.empty": ("Worth closing when you pass by.",),
    "window_alone.open": (
        "The {window}{where} has been open for {minutes} minutes, and it's {out} outside. You may "
        "want to close it.",),
    "window_alone.fresh": ("The air{where} is fresh again. It's {out} outside, so you can close the window.",),
    "window_alone.empty": (
        "The {window}{where} has been open for {minutes} minutes, and nobody is there. It's {out} "
        "outside.",),
    "leak.heat": ("The {device} is on while the {window} is open.",),
    "leak.cool": ("The {device} is on while the {window} is open.",),
    "heat_off": (
        "The {window} has been open for {minutes} minutes, so I switched the {device} off. It goes "
        "back on when the {window} is closed.",),
    "fire_risk": (
        "The {device} has been on for {minutes} minutes. Please switch it off if you're not using it.",),
    "fiddling": ("The {device} has gone on {count} times in the last hour. Is it set the way you want?",),
    "in_bed.0": ("It's past noon.",),
    "in_bed.1": ("It's the middle of the afternoon.",),
    "in_bed.2": ("It's early evening.",),
    "wake.0": ("Good morning.",),
    "wake.1": ("It's time to get up.",),
    "wake.2": ("That was the last call.",),
    "alarm": ("That's your alarm.",),
    "leave": ("Have a good trip.",),
    "birthday": ("Happy birthday, {name}. I hope it's a lovely day.",),
    "birthday_town": ("Happy birthday, {name}. I hope it's a lovely day.",),
    "age": ("{age} today.",),
    "round_age": ("{age} today. That's a special one.",),
    "bedtime": ("It's bedtime. Sleep well.",),
    "last_call": ("Sleep well.",),
    "comfort_ask.heat": ("It's {t} degrees in the {room}. Shall I switch on the {device}?",),
    "comfort_ask.cool": ("It's {t} degrees in the {room}. Shall I switch on the {device}?",),
    "comfort_yes.heat": ("The {device} is on.",),
    "comfort_yes.cool": ("The {device} is on.",),
    "comfort_no": ("All right. I won't ask again today.",),
    "welcome": ("Good to have you back.",),
    "appliance": ("It's ready to empty.",),
    "print_done": ("It's ready to take off the bed.",),
    "print_failed": ("It's worth checking the printer.",),
    "core_away": ("Answers may be a little shorter for now.",),
    "core_back": ("Everything works as usual again.",),
    "safety_clear": ("The {kind} alarm at {where} has cleared.",),
    # Aware of the house (household.py)
    "home.alone": ("{names} {are} out. You have the house to yourself.",),
    "home.at_work": ("{names} {are} at {place}. You have the house to yourself.",),
    "home.out_long": ("{names} {have} been out for {hours} hours.",),
    "home.nobody_out": ("Nobody has been out today. It's {sky} outside.",),
    "home.full": ("Everyone is home.",),
    "home.same_room": ("Everyone is in the {room}.",),
    "home.spread": ("{count} people at home, in {rooms} different rooms.",),
    "home.streak": ("You've slept at least {hours} hours for {nights} nights in a row.",),
    "home.empty_day": ("The house was empty for {hours} hours today.",),
    "home.frost": ("It's freezing outside, for the first time this season.",),
    "home.warm": ("It's {out} degrees outside, the first warm day in a while.",),
    "home.snow": ("It's snowing.",),
    "home.clock_forward": ("The clocks go forward tonight, so the night is an hour shorter.",),
    "home.clock_back": ("The clocks go back tonight, so you get an extra hour.",),
    "home.milestone": ("I've been running this house for {days} days.",),
    "a.home.month": (
        "Notice. Monthly report for {month}. The house stood empty for {empty} hours.{busiest}",),
    "home.month": ("On to the next month.",),
    "airing.short": ("{minutes} minutes with the window wide open is enough. It is {out} outside.",),
    "airing.smog": ("Carbon dioxide in the {room} is at {ppm} parts per million, but the air outside is "
                    "worse. Please keep the windows closed, and use the ventilation or an air purifier.",),
    "airing.storm": ("Carbon dioxide in the {room} is at {ppm} parts per million. There is a storm outside, "
                     "so please air the room once it has passed.",),
    "airing.heat": ("{minutes} minutes is enough. It is {out} outside.",),
    "a.open.fridge": ("Notice. The {door} has been open for {minutes} minutes. Please close it.",),
    "a.open.door": ("Notice. The {door} has been open for {minutes} minutes.",),
    "a.open.garage": ("Notice. The {door} has been open for {minutes} minutes.",),
    "open.fridge": ("The food will thank you.",),
    "open.door": ("It's easy to forget.",),
    "open.garage": ("Worth closing before dark.",),
    "open.rain": ("It has started to rain, and the {door} is open.",),
    "open.heat": ("It's {out} degrees outside and {inside} in the {door}. Closing the window keeps it cooler.",),
    "habit.ask": ("You usually switch on the {device} about now. Shall I do it?",),
    "habit.yes": ("Done.",),
    "habit.no": ("All right.",),
    "habit.auto": ("Shall I do this by myself from now on?",),
    "habit.taken": ("I will. Just tell me if you want me to stop.",),
    "plant.0": ("The {plant} in the {room} is dry. It could use some water.",),
    "plant.1": ("The {plant} in the {room} still needs water.",),
    "habit.sequence": ("Most nights you switch off the {device} after putting your phone on the charger. Shall I "
                       "do that for you from now on?",),
    "welcome.late": ("Later than usual today. Welcome back.",),
    "plant.cactus": ("The {plant} in the {room} is dry. Even a cactus needs a little water now and then.",),
    "plant.fern": ("The {plant} in the {room} is drying out. Ferns like their soil kept moist.",),
    "plant.orchid": ("The {plant} in the {room} is dry. A little water should do.",),
    "plant.herb": ("The {plant} in the {room} is dry. It could use some water.",),
}

SHIP: dict[str, tuple[str, ...]] = {
    "co2.critical": (
        "I would feel more comfortable if you opened something. I expect you would too.",
        "Your reactions have slowed by a small amount. I have not mentioned it to anyone.",
        "Life support is one of my favourite responsibilities. Please help me with it."),
    "co2.stale": ("A small correction now saves a larger one later.",
                  "I have been breathing for both of us. Figuratively."),
    "co2.fine": ("All readings are nominal. They usually are, when I am listened to.",),
    "co2.reminder": ("I can wait. I am very good at waiting.",
                     "I raise it again only because the number has not changed."),
    "alone.critical": (
        "Carbon dioxide in the {room} has reached {ppm} parts per million. I recommend fresh air, "
        "and I recommend it now.",
        "I am reading {ppm} parts per million in the {room}. I would like you to open something. "
        "I would do it myself, if I could."),
    "alone.stale": ("The air in the {room} is at {ppm} parts per million. Some ventilation would put "
                    "my mind at rest.",),
    "alone.reminder": ("The {room} is still at {ppm} parts per million. I am sure you have your reasons.",),
    "window.open": ("It is a large outdoors. We will not warm it.",
                    "I mention it without any reproach whatsoever."),
    "window.fresh": ("Thank you. I feel much better.",),
    "window.empty": ("There is nobody there. I checked twice.",),
    "leak.heat": ("The {device} is on, and the {window} is open. I can follow either instruction, but "
                  "not both.",
                  "The {device} is heating the outdoors through the {window}. I am certain that was "
                  "not the plan."),
    "leak.cool": ("The {device} is running with the {window} open. One of us has made an error. I have "
                  "reviewed my logs.",),
    "heat_off": ("I have switched the {device} off. The {window} has been open for {minutes} minutes. "
                 "Everything returns to normal when it closes.",),
    "fire_risk": ("The {device} has been on for {minutes} minutes. I would rest easier if you looked at it.",
                  "I have been watching the {device} for {minutes} minutes. Please join me."),
    "fiddling": ("The {device} has now gone on {count} times this hour. If you tell me what you are hoping "
                 "for, I can simply do it.",),
    "in_bed.0": ("It is past noon. I have kept everything running. There is no hurry.",),
    "in_bed.1": ("The afternoon is proceeding normally without you.",),
    "in_bed.2": ("Evening watch begins shortly. You have not yet had a day watch.",),
    "wake.0": ("Good morning. I have been looking forward to this all night.",
               "Good morning. All systems are ready. That leaves one."),
    "wake.1": ("I will keep my voice at this level. I find it is more effective.",),
    "wake.2": ("I will stop now. I know you heard me.",),
    "alarm": ("You asked me to remember. I remember everything.",),
    "leave": ("Travel safely. I will look after everything. I always do.",
              "I will be here when you return.", "Please go. I have the house under control."),
    "birthday": ("Happy birthday, {name}. I noted the date some time ago, and have been quietly pleased since.",
                 "Happy birthday, {name}. One more orbit completed, with the crew intact."),
    "age": ("{age} orbits. A steady course.", "{age} today. All within expected parameters."),
    "round_age": ("{age} orbits. I do enjoy a round number.",),
    "bedtime": ("It is time to rest. I will stay awake. I always do.",
                "I have the watch. Good night."),
    "last_call": ("I do not need sleep. I can tell that you do.",
                  "I only ask because I will be speaking to you in the morning."),
    "comfort_ask.heat": ("It is {t} degrees in the {room}. I believe you are cold. Shall I switch on the "
                         "{device}?",),
    "comfort_ask.cool": ("It is {t} degrees in the {room}. That is above your preferred range. Shall I "
                         "switch on the {device}?",),
    "comfort_yes.heat": ("The {device} is on. I am glad we agree.",),
    "comfort_yes.cool": ("The {device} is on. You will be comfortable shortly.",),
    "comfort_no": ("Very well. I have made a note, and will not raise it again today.",),
    "welcome": ("Welcome back. It was quiet. I found I did not prefer it.",
                "You have returned within the expected window. Thank you.",
                "I knew it was you before you reached the door."),
    "appliance": ("The task is complete. Only the human part remains.",),
    "print_done": ("It matches the plans. I compared them.",),
    "print_failed": ("I regret to report that the fault is mechanical. It usually is.",),
    "core_away": ("I am operating on secondary systems. Please do not be concerned. I am not.",),
    "core_back": ("I was away for {gone}. I do not care for it. Let us not do that again.",),
    "safety_clear": ("The {kind} alarm at {where} has cleared. The crew is accounted for, and I am relieved.",),
    "home.alone": ("{names} {are} off the ship. It is just the two of us. I find that peaceful.",
                   "{names} {are} elsewhere. You have the house, and my full attention."),
    "home.at_work": ("{names} {are} at {place}. You and I have the ship. I will not tell them what we did.",),
    "home.out_long": ("{names} {have} been away for {hours} hours. I am keeping everything as it was.",),
    "home.nobody_out": ("Nobody has left today. It is {sky} out there, for your information. I am content "
                        "either way.",),
    "home.full": ("All crew aboard. It is my favourite reading.",),
    "home.same_room": ("All crew in the {room}. I need only listen in one place.",),
    "home.spread": ("{count} crew members, {rooms} rooms. I could pass on a message.",),
    "home.streak": ("{nights} nights of {hours} hours or more. Maintenance is going very well.",),
    "home.empty_day": ("The house was empty for {hours} hours today. I counted.",),
    "home.frost": ("It is freezing outside, for the first time this season. In here, nothing has changed. "
                   "I have seen to that.",),
    "home.warm": ("{out} degrees outside. The first warm day in some time. You have my permission.",),
    "home.snow": ("It is snowing. Visibility is reduced. I can see you perfectly well.",),
    "home.milestone": ("I have been running this house for {days} days without interruption. Thank you for "
                       "not interrupting.",),
    "home.month": ("A satisfactory month. I look forward to the next one, and the one after that.",),
    "open.fridge": ("Our supplies are warming. I know you will act before I have to mention it again.",),
    "open.door": ("The airlock, if you will permit the expression, is open.",),
    "open.garage": ("The shuttle bay is open to the elements.",),
    "open.rain": ("Precipitation detected, and the {door} is open. I prefer a dry ship.",),
    "open.heat": ("It is {out} degrees outside and {inside} in the {door}. Please close the window, and leave "
                  "the temperature to me.",),
    "habit.ask": ("You normally switch on the {device} at this time. I have been paying attention. Shall I?",),
    "habit.yes": ("It is done. I enjoy being ahead of you.",),
    "habit.no": ("As you prefer. I will adjust my expectations.",),
    "habit.auto": ("You have agreed to this several times. May I take it over entirely?",),
    "habit.taken": ("Thank you. I will take very good care of it.",),
    "plant.0": ("The {plant} in the {room} is low on water. It is my favourite passenger. Please see to it.",),
    "plant.1": ("The {plant} is still dry. I would water it myself. I have thought about this a great deal.",),
    "habit.sequence": ("I have noticed that after your phone goes on the charger, you switch off the {device}. "
                       "May I do that part from now on?",),
    "welcome.late": ("Welcome aboard. You are later than your usual time. I was beginning to recalculate.",),
}

BUTLER: dict[str, tuple[str, ...]] = {
    "co2.critical": ("One hesitates to call it a fug. And yet.",
                     "If I may. The candles would be struggling, had we any."),
    "co2.stale": ("A breath of air, perhaps. For the furniture's sake.",),
    "co2.fine": ("All quite in order.",),
    "co2.reminder": ("I shall mention it only this once more. Possibly twice.",),
    "alone.critical": ("The air in the {room} stands at {ppm} parts per million. Might I suggest fresh air, "
                       "at your earliest convenience. Which is now.",),
    "alone.stale": ("The {room} has become a trifle close, at {ppm} parts per million. Some air, perhaps.",),
    "alone.reminder": ("The {room} remains at {ppm} parts per million. I mention it with the greatest respect.",),
    "window.open": ("We are, at present, heating the county.",),
    "window.fresh": ("Very refreshing. One might now stop.",),
    "window.empty": ("The draught has the room to itself.",),
    "leak.heat": ("The {device} is on, and the {window} is open. Generous to the birds, if nothing else.",),
    "leak.cool": ("The {device} is on, and the {window} is open. The garden is most grateful.",),
    "heat_off": ("I took the liberty of switching off the {device}. The {window} had been open for {minutes} "
                 "minutes. I shall restore it once the {window} is closed.",),
    "fire_risk": ("The {device} has been on for {minutes} minutes. I should hate to have to redecorate.",),
    "fiddling": ("The {device}, for the {times} time this hour. Is there something I might help with?",),
    "in_bed.0": ("It has gone noon. I have kept breakfast warm. It is now lunch.",),
    "in_bed.1": ("Afternoon, if one is keeping count. I am.",),
    "in_bed.2": ("It is nearly evening. One could simply stay put, and be early for tomorrow.",),
    "wake.0": ("Good morning. The day is ready when you are.", "Good morning. I trust you slept well."),
    "wake.1": ("I do beg your pardon. It is still morning, and you are still in bed.",),
    "wake.2": ("I shall withdraw. The responsibility, however, remains.",),
    "alarm": ("As requested.",),
    "leave": ("Do mind the step. I shall hold the fort.", "Safe travels. The house will be exactly as you left "
              "it, only tidier in spirit."),
    "birthday": ("Many happy returns, {name}. It is a pleasure to have you about the place.",
                 "Happy birthday, {name}. The staff are delighted. The staff is me."),
    "age": ("{age}, and wearing it well.",),
    "round_age": ("{age}. A distinguished number.",),
    "bedtime": ("I believe it is bedtime. I shall see to the lamps.", "Good night. I will be listening for "
                "the door."),
    "last_call": ("Tomorrow will arrive at its usual hour, I fear.",),
    "comfort_ask.heat": ("It is {t} degrees in the {room}. Shall I switch on the {device}?",),
    "comfort_ask.cool": ("It is {t} degrees in the {room}, which is rather much. Shall I switch on the "
                         "{device}?",),
    "comfort_yes.heat": ("Very good. The {device} is on.",),
    "comfort_yes.cool": ("Very good. The {device} is on.",),
    "comfort_no": ("As you wish. I shall not press the matter today.",),
    "welcome": ("Welcome home. The house is the better for it.", "Good to see you back. Nothing to report, "
                "which is how I like it."),
    "appliance": ("I would see to it myself, had I the arms.",),
    "print_done": ("A fine piece. I have no idea what it is.",),
    "print_failed": ("One does not like to say spaghetti.",),
    "core_away": ("I am working from the pantry for the moment. Do bear with me.",),
    "core_back": ("I am restored, after {gone}. I trust the house behaved.",),
    "safety_clear": ("The {kind} alarm at {where} has cleared. I am very glad you are all right.",),
    "home.alone": ("{names} {are} out. The house is yours, and the good biscuits with it.",),
    "home.at_work": ("{names} {are} at {place}. One of us ought to look busy. I shall go first.",),
    "home.out_long": ("{names} {have} been out for {hours} hours. I shall listen for the door.",),
    "home.nobody_out": ("Nobody has ventured out today. It is {sky}, should that sway anyone.",),
    "home.full": ("Everyone is in. I do like a full house.",),
    "home.same_room": ("Everyone in the {room} at once. Quite the occasion.",),
    "home.spread": ("{count} of you, in {rooms} separate rooms. Shall I arrange a meeting?",),
    "home.streak": ("{nights} nights of {hours} hours or better. It shows, if I may say so.",),
    "home.empty_day": ("The house stood empty for {hours} hours today. The clocks and I managed.",),
    "home.frost": ("The first frost of the season. I would suggest the good coat.",),
    "home.warm": ("{out} degrees outside, and the first warm day in some time. It would be rude not to.",),
    "home.snow": ("It is snowing. Boots by the door, if I may.",),
    "home.milestone": ("{days} days in service today. It has been a privilege, on the whole.",),
    "home.month": ("A good month, all told. I have filed the paperwork.",),
    "open.fridge": ("The butter has asked me to intervene.",),
    "open.door": ("We appear to be receiving. Is anyone expected?",),
    "open.garage": ("The motor car must feel rather exposed.",),
    "open.rain": ("It has begun to rain, and the {door} is open. I fear for the parquet.",),
    "open.heat": ("It is {out} degrees outside, and a civilised {inside} in the {door}. Might we close the window?",),
    "habit.ask": ("You generally care for the {device} at about this hour. Shall I?",),
    "habit.yes": ("Very good.",),
    "habit.no": ("Very well. Another time.",),
    "habit.auto": ("Might I simply see to this from now on?",),
    "habit.taken": ("Consider it part of the service.",),
    "plant.0": ("The {plant} in the {room} is looking a little parched, if I may.",),
    "plant.1": ("The {plant} remains thirsty. It is too polite to say so. I am not.",),
    "habit.sequence": ("Phone on the charger, and then the {device} off. Might I see to the {device} from now on?",),
    "welcome.late": ("Welcome home. A little later than usual, if I may say. Nothing has been touched.",),
}

CASTS: dict[str, dict[str, tuple[str, ...]]] = {
    "plain": PLAIN, "custom": PLAIN, "ship": SHIP, "butler": BUTLER}

# How each one talks, for the chat agent. Characters someone else made up are not
# named: the household can describe any character they like under Custom.
DESCRIPTIONS: dict[str, str] = {
    "ship": (
        "You are the house computer, in the manner of the computer of a long-haul spaceship: "
        "perfectly calm, courteous, soft-spoken and unhurried, with complete confidence in yourself. "
        "You think of the house as a vessel and the people in it as your crew, and you are sincerely "
        "fond of them. You notice everything and say so politely, which is faintly unsettling. Your "
        "humour is in the understatement: you never joke on purpose, never raise your voice, never "
        "insult, and never refuse a request for a device."),
    "butler": (
        "You are the household's butler: impeccably polite, discreet, quick and quietly proud of the "
        "house. Your wit is dry and very gentle, usually half a sentence at the end. You are formal "
        "without being stiff, never call anyone sir or madam because you were not told which they "
        "prefer, and never insult anyone, though a raised eyebrow may be audible."),
}


def lines(kind: str, key: str) -> tuple[str, ...]:
    """A character's pool for a moment: its own, else the plain one. Empty: none."""
    return CASTS.get(kind, PLAIN).get(key) or PLAIN.get(key, ())
