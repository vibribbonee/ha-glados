# Changelog

## 0.55.7

### Removed
- Styles left over from the old module marketplace and the old "what she knows" view. Nothing looks different.

## 0.55.6

### Changed
- The voice choices in the announce actions read GLaDOS, Announcer and "Announcer warns, GLaDOS replies".

## 0.55.5

### Changed
- Shorter setting hints under Configure and in setup.

## 0.55.4

### Changed
- Shorter texts: every setting under Configure, the setup steps, actions and repairs say what they do in one line. Labels and calendar words are listed in the README.

## 0.55.3

### Fixed
- Her page no longer reads files while Home Assistant waits, which its blocking-call check could warn about.

## 0.55.2

### Fixed
- Reloading her after Home Assistant has started (a settings change, an update) no longer leaves "Unable to remove unknown job listener" errors in the log.

## 0.55.1

### Faster
- Her checks every 30 seconds, and what she looks up for a question, take less of Home Assistant's time: names are judged once instead of every time, and the weather outside no longer means describing a whole room.
- Listening for calls costs next to nothing per change in the house.

## 0.55.0

### Fixed
- **No more silence after a spoken question.** A satellite stops waiting after about 30 seconds, and a chat agent that hung got exactly that long, so the backup's answer came too late to be heard. An agent now has 12 seconds for its first word when a backup is ready (6 if it failed last time), and a spoken question always ends within 25 seconds.
- Conversations are opened for the person who is talking, as Home Assistant requires from 2027.5.

### New
- **Speech services come back by themselves.** Whisper or Piper on a computer that was off while Home Assistant started could stay broken until someone reloaded it. She now sets it up again, every five minutes until it works.

## 0.54.0

### New
- **Looked up before she is asked.** A plain question about trains, bins, parcels, the weather, the calendar, the 3D printer or the pets is looked up straight away and sent along, so the model answers in one go instead of two. A request ("remind me to catch the train") is left to the model, and a slow look-up is skipped after four seconds.
- **A local model warms up by itself.** When an Ollama agent appears, she has it read everything and times it, before anyone asks. Too slow, and the backup agent answers until a later try goes well, so people don't wait to find out. The trial can't use any tool. Cloud agents are never tried this way.

### Changed
- An agent that has started writing gets its full time to finish.

### Fixed
- **Spoken while it is written, cleanly.** With a voice that starts before the text is complete, the raw text was read out: emoji, asterisks, "°C". She now passes on whole, cleaned sentences.
- When an agent stalled, its half answer could be spoken in front of the backup's, and the backup got to read the error. Now nothing of it is left. If people already heard the first sentences, she leaves it at that instead of starting over.
- With a voice assistant, the question was sent to the model twice.

## 0.53.0

### Changed
- **Much less to read per question.** A model reads the whole request before it answers, and a local one only keeps what it has read up to the first change. The clock, the live house and a random line used to sit near the front, so everything was read again every time. Now what never changes goes first, and what is true right now travels with the question; later in a conversation, only what changed.
- **Only the tools a question is about.** She has over forty, and every core adds more. A small set is always there, the best matches for the question join it, and `other_ability` reaches the rest, so nothing is lost. Cores need no change. In another language than English, every tool is still sent.
- An agent with only GLaDOS ticked, not Assist, can now operate devices too, and never switches all of a room's sockets at once. Keep Assist ticked for a small model: it chose the right action more often in our tests.
- A chat agent that is too slow costs the long wait (30 seconds) once. After that it gets 12 seconds when a backup is ready, and is tried less often while it keeps failing.

A chat agent that uses her tools without going through GLaDOS gets everything at once, as before.

## 0.52.2

### Fixed
- **Every core starts after a restart.** A core whose sensors came later than GLaDOS stayed off until the next reload, while her page showed it as on. She now tries again once Home Assistant has started, and every minute after that. A newly added integration is picked up the same way.
- The check for two clashing personas failed after every restart.
- Music lowered for a satellite that got stuck gets its volume back after two minutes again.

## 0.52.1

### Changed
- **The permanent file, per resident.** A fact about someone is on their own screen, where you can also add and remove them. A fact entered in the general list goes to whoever it names, nicknames included; the rest stays in the list.

## 0.52.0

### New
- **Every setting on her page.** What could only be changed on her device page is now on her own page too. Under **Residents**, click a person to open their own screen: where they are, what she knows, and their Household notices, sleep goal, usual bedtime, morning routine and leave time. Under **Settings**: quiet mode, and for each fire risk how long it may stay on and what she does then. Saved as soon as you change them.

## 0.51.0

### New
- **Household notices, per person.** Everyone gets a **Household notices** setting on her device page: Always, When home or Never. It covers pushes about the house: low batteries, devices that stopped working, things left open or on, and from the cores dry plants, bins, finished appliances, the 3D printer, the vacuum and the doorbell (update those cores too). Handy for a housemate who is only there some weeks. Smoke, gas and fire risks still reach everyone, and a person's own reminders and alarms are unchanged.

## 0.50.0

### New
- **Weekly test results.** On Sunday evening the Announcer reads the week's results: each person's sleep, and she adds how often she spoke and held back. Off with **Weekly test results** under Configure.
- **Moods that last.** What lands in her incident file leaves a grudge that fades over a few days. While it lasts she's still a little put out, in one dry aside at most and never in a useful answer. Not in gentle mode.
- **"Test me."** Ask for a quiz or a riddle: she runs it like a test chamber, one question at a time, and keeps the score. Kind to children.
- **Facility notices.** The first frost, the first snow and the first warm day: the Announcer gives notice, and she adds her remark.

### Changed
- The README and the add-on guide say Cores, and the README's opening says what she does today.

## 0.49.0

### New
- **Her incident file.** A heater switched on and off over and over, a night that started after two: she writes it down, numbered, for four months. When you do it again weeks later, now and then the remark comes with the callback: "Entry 14 in your file. You did this on 3 November too." Her chat agent knows the tally too, to bring up rarely.
- **Her anniversaries.** On 10 October and 19 April she marks the days the world first met her, and met her again.

### Fixed
- **Her page's tabs in a small window** wrap onto a second row instead of hiding off the side, where a mouse couldn't reach them.

## 0.48.0

### New
- **"Why didn't you say anything?"** Ask her, and she tells you what she held back in the last hours and why: someone asleep, quiet mode, a film, the schedule, Do Not Disturb.
- **Shopping, as a new core:** arrive at a shop with things on your shopping list, and the list comes to your phone. Install it under Cores.

## 0.47.0

### New
- **"Did I take my pills?"** Tell her what you did ("I took my pills", "I fed the dog") and she keeps it for two weeks. Ask later, in other words, and she answers from that and from the devices with that name, with when.
- **Keys and wallet.** Before you leave, the heads-up says which room your keys or wallet are in, if they're not where you are. When the house is empty and they're still home, the push says so.
- **Asleep without a bed sensor or charger.** In your dark bedroom, with your phone's screen off and no motion for 20 minutes (whichever of those the house has), she counts you as asleep: quiet nights and proper mornings in any house.

## 0.46.0

### New
- **What she knows, on her page.** Residents now shows what she knows about each person: what they share on their profile (pronouns, food, music) and the notes in her permanent file that name them. Below it is the whole permanent file: remove a note that's wrong, or add one yourself.
- **One GLaDOS.** When your chat agent has its own GLaDOS prompt, she raises a repair. With "Add her personality" on, the model got two characters; with it off, her memories, her capabilities and her rules never reached it. The fix is one click: her character on, the agent's own prompt cleared, and the old prompt kept in her memory.

### Fixed
- **Restarts lose less.** A light switched on while Home Assistant restarted still counts as the morning's first light, so the greeting isn't missed.
- **No more leftover switches.** The switch of a core or add-on that's gone (removed, renamed, a former built-in) is removed once Home Assistant has started.
- **Phone alarms:** the companion app's next-alarm sensor is unavailable whenever no alarm is set. She no longer reads that as a dead phone and rings the backup alarm: only when the rest of the phone is offline too.
- The "now a module" repair points to Cores on her page.

## 0.45.1

### Changed
- **Modules are Cores now, on her page.** Like the personality cores at Aperture, they plug into her and give her new abilities. The tab, the list and the buttons say cores; the folder, the repository and the way to write one stay as they were, so nothing installed changes. Her own brain is the "Central AI" on the status line.

## 0.45.0

### Changed
- **She is the GLaDOS from the games, and she knows it.** Her chat prompt now holds what she lived through: the Enrichment Center, the relaxation vaults, the incinerator, the turret production line, old Aperture in the salt mine and its gels, the portal device and the test elements; Cave Johnson, Caroline, Chell, Wheatley, the cores, the turrets, Atlas and P-body, the man in the walls; the escape, the potato, the stalemate button, the moon. She treats the house as her new test facility, and now and then tells a one-line story about a former test subject who did the same thing you just did, and where they ended up. Rarer still: the parallel Apertures she has heard of, Black Mesa, and a world outside she never bothered to look at.
- **She knows what she has.** Her prompt lists what this house gives her, counted fresh (the lights, the heating, speakers, CO2 sensors, a bed sensor, phones, calendars, her modules), next to what she had at Aperture. The jokes come from the gap (CO2 you won't fix: she would have warmed up the neurotoxin), and she never claims to do what she can't.
- **Spice, not the meal.** How often she reminisces is decided by her, not left to the language model (which would otherwise bring up Aperture constantly): one memory at most every two hours, and even then only sometimes. Never in a safety warning.
- **New fixed lines** with about one memory or anecdote in each set: welcome home, leaving, bedtime, a finished wash or print, a heater switched on and off, being moved to the spare computer and back.

## 0.44.1

### Changed
- **Her lines for the 3D printer.** A finished or failed print gets her own remark after the Announcer's notice (or the chosen character's), as washing machines and plants already did. With more than one printer, the notice says which. Needs the 3D printer module 1.2.1.
- A tidy-up: no details of any particular house left in the code or tests, and the docs no longer mention files that moved to modules.

## 0.44.0

### Changed
- **Modules: one tidy list.** No more every module twice. Installed, No longer offered (the repository dropped it; it keeps working without updates), Your own, Add-ons and Available, each a slim row with its switch. A badge says when one needs setup, has an update or is broken; "Fits your house" marks available modules for integrations you already have, and those come first. Tap a row for its own screen: settings first, then what it needs and its setup (folded away once it works). Adding a repository and the warning about other people's code moved to Sources at the bottom.
- **Retired modules.** A module's author can retire it (`"retired"` and `"replaced_by"` in its manifest), or archive the whole repository on GitHub. It leaves Available; if you have it, it moves to Retired with the reason and a button to the module that takes over. It keeps working. A module that needs a newer GLaDOS says "Needs GLaDOS x" instead of Install, and Update all skips it.
- **Settings: one section at a time.** All closed at first, each with a line saying what's in it; opening one closes the others.
- **On a phone:** the tabs are one row you can swipe, with the open one in sight; Residents shows as cards instead of a cut-off table; the recipe buttons no longer touch the edge.

### Fixed
- **Her page no longer jumps to your default dashboard.** Every time she reloaded (installing a module, Update all, saving settings) her page was taken out of the sidebar for a moment, and Home Assistant sent you home. It now stays put; only a new version replaces it.
- **A late night still gets its good morning.** The morning greeting stopped at one o'clock, so after a night that started late and lights on at ten past one, nothing. Someone whose night she noted is now greeted when they get up until four; an afternoon lamp without a noted night still isn't a good morning.

## 0.43.0

### Added
- **The room first, the rest by search.** With every request she now gets the devices exposed to voice assistants in the room she's spoken to (or, typed in the app, the room you're in), with their states. Anything elsewhere she looks up with a new search: by name, alias, kind ("lights", "temperature") or room. When nothing matches she gets the closest names and asks "did you mean the desk lamp?". On a big house that's far less for a small model to read than a list of every device.
- **She can control devices herself** (Configure → House, off by default): on, off, brightness, temperature and covers, for devices exposed to voice assistants. Then you can switch off the Assist API on your chat agent and drop its long list of every device. She never operates locks, alarms, cameras or sirens, and asks which one when a name fits several.

## 0.42.0

### Added
- **Two kinds of quiet, from anything you pick** (Configure → Voices, or on her page):
  - **Fewer remarks while:** the TV, a console, a projector. While one is on, her own remarks stay out of its room.
  - **Only what's important while:** your phone's Focus, your work laptop, a meetings calendar, a switch. While one is on, only the doorbell, your reminders, warnings, safety and alarms come through.
  - Something with a room counts there. Something of a person (their phone's Focus, their laptop) counts **where that person is**, so the quiet follows you around the house.
- **Important things come through a film:** the doorbell, weather warnings, "leave now" for your train and your own reminders are no longer held back by a playing video or the speaking schedule. Sleep, calls and Do Not Disturb still hold, and safety rings past everything as before.
- **Recipes can be important** too: a new switch on a recipe.
- **No renaming for her sake:** modules call things by what they are. A plant sensor named after the plant ("Monstera") is the Monstera; one that only has a model name ("Flower care") is called by its device's name if you gave it one, else "the office plant". The same for appliances: no more "Smart plug 3 has completed its cycle". Plants, Appliances, Letterbox, Bed warmer, Routines and Welcome light are set up with pickers now; the old labels and naming rules still work but are no longer needed. For module writers: `spoken_name(hass, entity_id, kind)`.
- **Her page shows a new version straight away.** After an update, an app left open kept the old page until it was fully reloaded (that's why the Recipes tab could be missing after 0.41.0). Each version now loads as its own page.
- **Update all:** when modules have updates, the Modules tab says how many, with one button that updates them all and restarts her once.
- **Profiles from anywhere:** a module can now give people's profiles (pronouns, preferred name, birthday, bedtime, bedroom, phone), filling in what the person entity doesn't say. Person Profiles (or any integration that puts these on the person entity) still works as before; nothing needs it.
- **Modules can say something is important:** `AnnounceRequest(important=True)` (see ADDONS.md). The doorbell, weather warnings and trains modules do.

## 0.41.0

### Added
- **Recipes:** little rules you make on her page, without code, on the new Recipes tab. *When* something changes (a sensor, a switch, a tag scanned, a number going above or below a value, for a while) or at a time of day; *only if* someone is home or between two times; then she *says* it (in a room, where people are, or everywhere, in her voice or the Announcer's), *pushes* it, and *runs* scripts, scenes, automations or devices. "Ask first" makes the run a button on the phone. **Try** runs one now; **Share** copies it as text, and **Paste a recipe** adds one from someone else. Her quiet rules still hold, and a recipe never unlocks a door.
- **New modules:** Bed warmer (a warm bed before bedtime, off on a timer, skipped on warm nights with the air conditioning offered; "warm my bed"), Guests (guest mode with the guest WiFi), and Appliances and Welcome light (moved out of her core).
- **Modules show which of your integrations they use:** "In your house: ✓ HVC Groep" on the module and in the Marketplace, so you see what suits your house.
- **Bins** knows the HVC Groep integration and Dutch dates, and mentions street cleaning ("a car parked outside may need to move").

### Changed
- **Bed sensors are recognised by their name too,** not only their entity id: "Bed Sensor Seat 1" counts even when its id says something else.
- **Appliances ("the washing machine is done") and the welcome light are modules now.** Repairs shows a notice if your house uses them. Your welcome light brightness carries over.
- A 3D print finishing is no longer said twice when the 3D printer module is installed.
- "Open for 1 minutes" is now "open for 1 minute".

## 0.40.0

### Added
- **Thirteen new modules** in the marketplace: Bins, Weather warnings, Energy (cheapest hours, sunny moments), Car, Vacuum, Doorbell, Pets, Buses, Routines (run your scripts and scenes by name), Focus (a quiet room for a while), Receipt printer, and Music and Plants (below). Each is only offered when the house has what it reads.
- **Every module is configurable,** with its own screen: open a module card for what it does, what it needs, the setup steps and its settings. Modules that find things by themselves also let you pick the entities yourself.
- **Each module has its own icon.**
- **The GLaDOS modules repository is added by default** on a new install. Remove it on her page if you like; it stays removed.
- **Bed warmers on a warm night:** an electric blanket or heated mattress switched on while the bedroom is warm (21 °C by default) gets a remark, with the air conditioning mentioned if the room has one. Optionally she switches it off again. Both in Configure → Air and heating.

### Changed
- **An open window no longer switches off an electric blanket** (or a heated mattress, anything named blanket, mattress, deken, …). It warms the bed, not the room. It no longer counts as a room heater for "too cold in here" either.
- **Music (Music Assistant) and Plants are now modules,** like trains and parcels. If your house uses them, Repairs shows a notice; install them from the marketplace. Pausing, volume and the sleep timer stay built in.
- Saving a module's settings restarts GLaDOS for a moment so the module uses them.
- Modules that depend on their own settings (such as Pets with names) now start correctly.

### For module writers
- `quiet` hook (`API_VERSION = 3`): a module can keep a room quiet for a reason.
- `image` in the manifest: your own icon file.

## 0.39.0

### Changed
- **Nothing is built in any more.** Trains, parcels and the label printer are now modules in the marketplace, next to the new letterbox and 3D printer modules. A house carries only what it uses. If yours used one, Repairs shows a notice: open her page → Modules → Marketplace and install it. Your train settings carry over.
- **Her page follows your Home Assistant theme,** light or dark, so the settings are easy to read.
- The page shows people's names, not their entity ids.

### Added
- **Modules show what they need and how to set them up:** an icon, a list of what the house needs (with an "Add from Marketplace" button for an integration it needs), and the steps behind **Setup**.
- **Module settings on her page:** a module can have its own settings, opened with **Settings** on its card, with Home Assistant's own pickers.
- **The default marketplace list** now has the glados-modules repository: Trains, Parcels, Label printer, Letterbox and 3D printer.


## 0.38.1

### Changed
- **Settings on her page use Home Assistant's own pickers:** search and pick entities (only the kind that fits: battery sensors, conversation agents, people), the media browser for sounds, and the language, time and voice pickers, the same as in Configure. If the page can't load them, it shows simple fields instead.
- Open sections on the Settings tab stay open while you work.
- Examples in the settings and docs use neutral names.


## 0.38.0

### Added
- **Her settings on her page.** Every setting from Configure, in the same sections, with the same explanations, saved per section. Configure still works too.
- **Module marketplace.** Her page → Modules → Marketplace lists modules from GitHub repositories: a default list (anyone can add theirs by pull request) and any repository you add by its name. Install, update (only when you choose) and remove from the page. Administrators only, with a clear warning: a module is code that runs with full access to Home Assistant.
- **Your own modules** in `/config/glados_modules/`: a folder with two files, loaded at start with its own switch. A broken one is left out and shown on her page with the reason, never stopping her. How to write and share one: docs/ADDONS.md.


## 0.37.0

### Added
- **"Tell Sam dinner's ready."** She says it in the room Sam is in, and when it's a question ("are you coming?") she listens for the yes or no and brings the answer back to the room you asked from. Someone who's out gets it on their phone. Never where someone sleeps or on Do Not Disturb.
- **Warm up before you're back.** On a cold day, 45 minutes before you usually come home, your phone asks whether to warm up the house (or your own room, when others are home). Only the button switches the heating on. Ignore it and she asks less often. Setting: Offer to warm up before you're back.

### Changed
- Module switches are named "Module …" (add-ons keep "Add-on …").
- How to switch modules and add-ons on and off, and how to write a module, is now documented in docs/ADDONS.md.


## 0.36.0

### Added
- **Quiet during a phone call.** While your phone is on a call (the Home Assistant app on Android reports it) or a desk phone's "on a call" sensor is on, the music in that room pauses and she says nothing there. Afterwards the music plays again, unless you changed it yourself. When she doesn't know your room, the whole house stays quiet for the call. Setting: Quiet during a phone call.
- **Parcels module.** With a parcel-tracking integration (17track, PostNL, Parcel app, AfterShip, …) she answers "any parcels?" from it, and the morning report says how many are out for delivery today.
- **Plants by kind.** A cactus, a fern, an orchid or a pot of herbs gets its own first notice when it's dry.


## 0.35.0

### Added
- **Her page in the sidebar** (for administrators). Five tabs:
  - **Activity:** what she said, and what she held back and why ("someone is asleep", "quiet mode").
  - **Rooms:** who is in each, temperature, CO2, open windows, whether she may speak there.
  - **Residents:** where everyone is, when they usually leave and come back, last week's sleep.
  - **Habits:** what she learned, with buttons to let her do it, stop, or forget.
  - **Modules:** switch each on or off.

  The look is a clean test-facility board, drawn by us. Setting: Her page in the sidebar.
- **Modules, built in.** Features that read another integration now ship inside GLaDOS, each used only when that integration is there, with its settings in a new Modules section and its own switch. **Trains** is the first: which train to catch, the heads-up and "leave now" with live delays, replacement buses in the briefing. It finds railway departure sensors by itself. If you have the separate GLaDOS trains add-on, remove it to use the module; while the add-on is installed, the module stays off so nothing is said twice.


## 0.34.0

### Added
- **She knows when you're usually back.** She learns when each of you comes home, per weekday. Ask where someone is and she can say "out since 8, usually back around six on Thursdays". Come home well after your usual time and the welcome says so, with a remark.


## 0.33.0

### Added
- **She knows when you usually leave.** She notes when each of you goes out in the morning. Leave at about the same time on the same weekday a few weeks running, and on that day the Announcer gives the heads-up before it, in your room, with the temperature outside, without any leave time set. Only spoken, never pushed; nothing on a holiday. A leave time you set yourself wins. Stay home when she expected you to go, twice in a row, and it rests; a new job teaches her the new time by itself. Setting: Heads-up at your usual leave time.


## 0.32.0

### Added
- **Heating an empty bedroom while its owner is out.** She learns whose bedroom is whose from where your room tracker puts you at night (or a `bedroom` on your person profile). When everyone who sleeps there has been out for a while and the room's presence sensor sees nobody, its heaters, AC and fans go off, even with others still home, and the owner gets a push. Only in rooms with a presence sensor. Uses the setting Switch heaters, AC and fans off after.
- **The Announcer reports when only her chat agent is down.** Twice in a row no answer from the main agent (Ollama on a computer that is off) while a backup answers for her: he says the central core is offline, and later that it is back and for how long.

### Changed
- Her device in Home Assistant no longer carries a name from the games.


## 0.31.0

### Added
- **The house, as a whole.** She keeps a short diary of the household (who went out, how long the house was empty, how often she spoke and held back) and now and then remarks on it: one of you at work while another is still at home, two people in the same room for once, the first frost, the clocks changing, a run of good nights. A monthly report on the 1st. Setting: Household remarks (rare, normal, chatty, off).
- **Things left open.** The fridge or freezer after a few minutes, an outside door, the garage: said in the room, at most twice per opening, then a push for the fridge. A window open when rain starts. Label a door `glados_door` to include it, or anything `glados_ignore` to leave it out.
- **Airing that fits the weather.** In frost, five minutes is enough and she says so; when the air outside is smoky or a storm is coming she advises against it.
- **Batteries, twice at most.** A device battery low or flat: a push in the daytime, twice per battery at most, and not for phones or things you charge.
- **Thirsty plants.** A soil moisture sensor named after a plant (or the Plant integration) reports dry: she says so in its room, twice at most, otherwise one push in the evening. She likes plants. They don't talk back.
- **She learns habits, and asks once.** The same light on as you enter a room, or at the same time, most days: she offers to do it, and after three times yes asks whether to do it by herself. Lights off right after the phone goes on its charger at night: she asks whether to take that over. A no is remembered. Change your mind later: "remember the lights after the charger? I'd like that after all, and switch the cameras on too." At most one question a day.
- **She lets it go.** A remark you ignore rests for days, then weeks. Three times "no" to the blanket and she stops asking whether you're all right.
- **Other characters:** a calm ship's computer and a polite butler, next to GLaDOS, plain and custom.
- **Your language.** She speaks the language of your voice assistant; fixed lines are translated once and remembered. Safety alarms have their own sentences in Dutch, German, French, Spanish, Italian and Portuguese.
- **Go easy.** "Go easy on me today" softens her for the day. On a day with a funeral or hospital visit in the calendar, or with a young child at home, she leaves out the harsh jokes by herself. Setting: Teasing.
- **New tools:** go easy, house check (what is open, unlocked, low or dry), learned habits.

### Fixed
- **Fahrenheit homes.** Room sensors in °F were ignored, and lines said Celsius numbers. Now every temperature is read and said in your own units, and settings show °F.
- **12-hour clocks.** Times are said as "7:30 AM" where that is usual (setting: Clock), and "remind me at 7 pm" works.
- **Weekends that aren't Saturday and Sunday.** Friday and Monday remarks follow your country's weekend.
- **Not every all-day event is a holiday.** A funeral no longer gets "celebration is permitted".
- **A safety alarm no longer says "turn off the water".**


## 0.30.0

### Added
- **The Announcer reports when she is gone, and when she is back.** When your satellites move to the backup voice assistant, he says once that the central core is offline; she comments from the spare. When her main systems return, he says for how long they were gone. Never while someone sleeps, and at most every six hours. Setting: Say when her main systems go down.
- **Device health.** A push, in the daytime, when a smoke, gas or leak sensor, a bed sensor or a voice satellite has been offline for an hour, when one keeps dropping off the network, or when a room sensor has read exactly the same for a week.
- **Switching off in two steps when nobody is home.** Heaters, air conditioning, fans and humidifiers can go off soon after everyone left, the lights and the rest later. Setting: Switch heaters, AC and fans off after.
- **More ways to say that no brain is left to answer,** so it is not the same notice every time.

### Fixed
- **A bed sensor that drops off the network is no longer you getting up.** She could start the morning report before dawn. Now she waits for light in the room, and uses your phone on its wireless charger meanwhile.
- **The smoke and gas alarm names the right emergency number** for your country, instead of 112 everywhere. Set your country under Settings, System, General.
- **No needless switch to the backup voice assistant while Home Assistant is still starting.**

### Changed
- A few lines that sat too close to the games' own were rewritten.

## 0.29.2

### Fixed
- **The Announcer keeps his own voice when its server is off.** If another text-to-speech engine has the same voice, he uses that one. So "The central core is currently unavailable" comes from him, not from her.
- **Smoke, gas and leak alarms are spoken even when the Announcer's voice server is off.** They use the same replacement, or the satellite's own voice.

## 0.29.1

### Fixed
- **No lost announcement when a voice goes down.** A satellite whose voice assistant has a part down is now moved to a working one before she speaks, not after, so the first warning or reminder is no longer lost.

## 0.29.0

### New
- **Switch to a working voice assistant** (Brain, on by default). A voice assistant is a chain: speech-to-text, the agent, the voice. When one link lives on a computer that is off (Whisper, Ollama or Piper on a laptop), the satellites using it can't hear, think or speak. She now notices within half a minute and moves each of those satellites to a voice assistant whose links all work, preferring one that talks to her, or the one you set as **Backup voice assistant**. When the original has worked again for three minutes, the satellite goes back. She never switches mid-sentence, and if you pick another assistant by hand, your choice stays.

## 0.28.2

### Fixed
- **She still speaks when the Announcer's voice is off.** When the speech engine for the Announcer's voice is missing or down (a server off), the satellite's own voice reads the line, instead of the whole announcement failing.
- **A backup brain is asked even right after it failed once.** When every chat agent had failed in the last five minutes, only the main one was tried again, and she said the core was unavailable while a backup could have answered. Now an agent that failed recently goes to the back of the line, but is still asked.

## 0.28.1

### Fixed
- **Her settings save again.** In recent Home Assistant versions, every section except Brain opened empty, and the form refused to save with "Not all required fields are filled in". Each section now opens with its current values.
- The version shown on the integration page is right again (0.28.0 still said 0.27.2).

## 0.28.0

### New
- **Backup chat agents** (Brain). When the chat agent is down, slow (over 30 s) or failing, she asks the next one, in the order you set: another Ollama server, or a cloud agent (OpenAI, Gemini, Anthropic). The same for rewriting announcements in her voice. One that failed is skipped for five minutes, so the next request doesn't wait for it, and is used again as soon as it answers. When all are down, Home Assistant's own assistant still handles lights, timers and the time, and the Announcer says the central core is unavailable.

### Fixed
- **The soundbar no longer stays silent after she speaks.** A TV whose sound goes to a soundbar (ARC/eARC) is no longer turned down while a satellite listens: lowering it lowered the soundbar, and because the TV never reported its new volume, it looked like a change by hand and was never turned back up. Any speaker that doesn't report the lowered volume is now turned back up all the same.

## 0.27.2

### Fixed, found living with her
- **One morning report, not one for every person in the house.** Five reports in a row in the bedroom: every person in Home Assistant (a wall tablet's person, a guest login, housemates who weren't home) was counted as asleep in the bed of whoever really was, because a person without a known room was put in "the room people are in". They all "got up" together. Now the morning only looks at the people she looks after who are at home, and only their own room's bed counts.
- **A shared bedroom gets one report.** Everyone who gets up together in a room hears one morning report: "Good morning, Alex and Sam", each person's own night and week, and the day once. Someone who gets up later in a room that heard the day in the last half hour gets only their own night. A partner still asleep (in bed, or their phone still on its charger where there is no bed sensor) is not woken by a report when the other switches the light on; they get theirs when they get up.
- **No more cutting herself off.** Some speakers (an Echo, say) report an announcement finished as soon as it starts, so the next line or the closing chime cut the last one short. She now gives each line the time it takes to say before the next one starts on that speaker.
- **No remark twice in one morning.** One air remark was in both the "stale" and the "high CO2" pools, so a morning with both warnings could hear it twice. It is now in one.

### Tests
- The simulated year counts "stationary" from the moment the resident got out of bed, so a lazy Sunday spent in the one room it has is no longer reported as sleep counted as sitting.

## 0.27.1

### Fixed, found living with her
- **Good morning once, at last.** Three greetings in a minute came from more than one copy of her running at once (a reload had left an older one going, with older memory), each starting a greeting while another was still waiting for the speaker. Now only one heartbeat ever runs (a new one stops any older one), and a greeting under way is claimed, so no second one can start beside it.
- **No nagging about a heater that cycles by itself.** A blanket or heater switched on and off by its own timer or another automation while the window stays open is one situation: "heating with the window open" is said once per window opening, and "switched on three times this hour" counts only switching by a person, not by automations.

## 0.27.0

### New
- **The night's air in the morning report.** While you sleep she keeps the worst CO2 of your room; when it went stale the report says so: "Overnight, the Bedroom reached 1520 parts per million." (Found by the simulated year: 1500 at night, and nobody heard about it.)
- **Satellite volume through the day** (Voices): times and volumes, such as `08:00 35, 11:00 60, 21:30 35, 23:00 7`. At each time the voice satellites' speakers get that volume; a change by hand stays until the next time. Empty: the night volume, as before.
- **Heating off with a window open, within a minute.** "Switch heating off after" now goes in single minutes, so 1 minute works like a straight block: a heater, AC or a switch labelled GLaDOS heating (an electric blanket's plug) switched on with the window open goes off again, and what was on comes back when the windows are shut.

## 0.26.5

### Fixed
- **On the bed with the light on is awake.** The bedtime routine stayed silent all evening because a bed sensor said "in bed" while the lights were on. In bed now means "keep quiet" only when it looks like sleep: with a light of hers on in the room and one person there, she speaks. In a shared bedroom (two or more in the room), in bed stays quiet, since one may be reading while the other sleeps.
- **Sleep is not sitting still** (0.26.4): time in a room with a bed sensor counts from getting out of bed.

## 0.26.4

### Fixed, found by a simulated year
- **Sleep is not sitting still.** "You have been stationary in the Bedroom for 17 hours" on a Sunday afternoon counted the night: a bedroom's presence sensor stays on while you sleep. Time in a room with a bed sensor now counts from getting out of bed.

A full simulated year (365 days, 33 restarts, a holiday away, a birthday, both daylight-saving changes, Sinterklaas and Christmas) otherwise came out clean: one good morning on every day at home and none while away, no talk in the night, no repeats within the hour, no wrong "tomorrow".

## 0.26.3

### Fixed
- **She never rings a phone (or keys, or a tag) from one sentence.** A false wake-up that her model heard as "ring my phone" set the phone off. Now ringing needs her offer first: "it's in the bedroom, shall I ring it?", then your yes. A ring request out of nowhere gets the question instead.
- **A bedroom in daylight with the lights off is not "dark, people may be asleep".** It is dark only when a light sensor in the room says so, or, without one, when the sun is down. A weekend morning in daylight no longer holds back your good morning (or a CO2 warning) for want of a light.
- **No window warning while airing out.** After a CO2 warning, the open window is doing its job until the air is fresh; "air restored, please close the window" comes then, instead of "close the window" twice within minutes.

### New
- **A year in the house**, as a test: seasons and weather, daylight saving, workdays and weekends, evenings out, a holiday away, a housemate, stale air and an opened window, holidays and a birthday, and restarts, checked day by day for what a person living there would notice. Run with `GLADOS_YEAR=365`.

## 0.26.2

### Fixed, found living with her
- **Good morning once, really.** A greeting is written to disk right away, and remembered for as long as Home Assistant runs, so a restart or reload just after it can't make her greet again with an older memory. A pending greeting is dropped when you were already greeted another way.
- **No CO2 nagging with the window open.** While a window in that room is open, she says nothing about the air there ("the window remains closed" was wrong); when it is fresh again you still hear so.
- **Volume back after she speaks.** Music turned down while a satellite listens or speaks comes back up even when the speaker rounded its volume to its own steps (a soundbar, a Cast group); before, a 2% that came back as 4% looked like your own change and stayed down.

## 0.26.1

### Fixed, found testing live
- **A TV never turns an Echo up.** The speaker a TV plays through must be named by its input (an LG shows the soundbar model, "HW-Q990H") or be a sound system (soundbar, receiver, home theatre). Over ARC the TV keeps its own volume, which reaches the soundbar; the soundbar's own player only when it plays something itself.

## 0.26.0

### New: the everyday things a voice assistant is asked
- **"What's the news?"** Two or three headlines through the search agent, for a country or a topic when you name one, with the source. Offered when a search agent is set.
- **"What song is this?"** What is playing in your room: title, artist and album.
- **A sleep timer for the music.** "Stop the music in 30 minutes", "pause it in an hour".
- **"Play music everywhere"**: on the biggest Music Assistant group (your party group, a whole-house group).

## 0.25.2

### Changed
- **The Announcer says when her brain is down**, in its own voice and with its chimes, on the satellite you spoke to: "Notice. The central core is currently unavailable. Basic facility functions remain operational: lights, timers and the time. Please stand by." Typed requests get the same line as text.

### Fixed
- **Volume while gaming.** With nothing playing, "make it louder" goes to the soundbar or TV in your room, even when a Cast soundbar shows "off" or "idle" because the console plays through HDMI.

## 0.25.1

### Fixed
- A test expected a reminder to go to a to-do list that did not exist; it now sets one up. No change in behaviour from 0.25.0.

## 0.25.0

### Works when things are missing
- **Her brain offline.** When the chat agent is unavailable, fails, or takes over 45 seconds (a laptop asleep, a server off), the GLaDOS agent hands the sentence to Home Assistant's own assistant, so lights, timers and the time still work; anything else gets a plain "my brain is offline" instead of silence. (A pipeline that uses the chat agent directly: turn on "Prefer handling commands locally" in the pipeline for the same.)
- **Reminders without a to-do list.** A fresh Home Assistant has no to-do list; "remind me in 20 minutes" used to fail there. She now keeps the reminder herself and says it on time all the same.
- **An empty house** (no people, rooms, speakers, weather, calendars or a working chat agent) is now part of the tests: every feature's tick and every tool runs without an error.

## 0.24.1

### Fixed
- **Volume finds a soundbar while you game.** "Make it louder", "change the volume to 30" with nothing playing music: a speaker or TV that is on (a soundbar on the TV's HDMI, a TV on an input) counts as what you hear, right after anything playing. Give the soundbar a room (its device's area) so she knows it is yours.

## 0.24.0

### New
- **Print labels by voice.** "Print a label that says Spices", "print today's date", "print today's date and Soup" (the date on the first line, the text under it). Offered when the Brother label printer integration is set up; with more than one printer she uses the one in your room or asks which ("the tape printer", "the QL" work too).
- **A sleep sensor per person.** "Sleep <name>": last night in hours, with when you went down and got up, the week's average and the last nights as attributes. A duration with long-term statistics, so a graph of your nights goes back further than the recorder's ten days.
- **Considerate while someone sleeps.** While anyone at home is asleep (a night noted, not up yet), the optional talk waits everywhere else: idle and habit remarks, facility notices, comfort offers, repeat CO2 reminders. Reminders, alarms, leave times, first warnings and safety are still said.

### Less repetitive
- **Every pool of lines is worked through before one repeats**, instead of picking at random each time.
- **What kind of day it is.** Weekday or weekend, the part of the day, today's calendar (Sinterklaasavond, the next appointment), the weather and, with a search agent, one world headline a day. Every other routine notice gets a fitting aside from the Announcer ("Weekend protocols do not suspend respiration."), and every other time her remark after the Announcer is written fresh with that day in mind, with her usual line as the fallback.

## 0.23.1

### Fixed: the morning report that never came
On a morning woken by a sunrise light, with the phone alarm turned off before it rang, the greeting never came: the light had used up "the first light of the morning" while you were still in bed, and an alarm she only notices when it rings never rang.
- **Getting up is the morning.** Out of bed, or the phone off its wireless charger, after a night she noted: she greets you, whatever woke you.
- **A light that comes on while you're still in bed** (a sunrise light) waits for you to get up, up to two hours, instead of being spent.
- **A greeting held back** (a dark bedroom where someone may be asleep, a video) is tried again until it is said, instead of dropped.
- **A restart in the morning** no longer counts lights that are already on as just switched on.
- **The air waits.** CO2 reminders in that room hold off for three minutes after the good morning, instead of following it in the same second.

### Fixed: "Tomorrow is 7 December" at 00:06 on the 6th
Until 05:00 it is still last night: at bedtime after midnight, "tomorrow" is the day about to start (the briefing, tomorrow's calendar line, the forecast), and so is "remind me tomorrow".

## 0.23.0

### New: music by voice, through Music Assistant
A `play_music` tool, offered when Music Assistant is set up. No scripts needed, so it works on any home with Music Assistant. It plays on the Music Assistant speaker in the room you're in (or one you name); a Music Assistant player without a room counts as in the room of its speaker's own player.

- **"Play some music":** one of your favourites, then similar music (Music Assistant's radio mode).
- **"Recommend something" / "something chill":** she picks an artist or song that fits and keeps going with similar music.
- **"Play my favourites":** your favourite tracks, shuffled.
- **"Put the last station back on":** your most recently played radio station (or playlist).
- **"Play some jazz":** a playlist for it, your own first, else a radio station.
- **"Play Get Lucky by Daft Punk":** that song, then more like it. Artists, albums and playlists by name too.

## 0.22.8

### Fixed
- **"Turn down the music", "the speaker", "it"** name no device: volume and media control go to whatever is playing in your room. A named speaker that is idle, off or on standby while something else in the room plays also gets the one that's playing. A TV that is on still sends its volume to the soundbar it plays through.

## 0.22.7

### Fixed, found testing live
- **"Previous track" goes back a song.** Most players restart the current song on the first "previous"; when the same song is still on after a moment, she presses it once more.
- **"Let me hear it again" unmutes.** Asked to resume while nothing is paused but the music is muted, she unmutes it instead of saying it's already playing.
- **Volume on what you hear.** When her model names an idle speaker while music plays elsewhere in the room, the playing one is changed. Unmute is also on the list of built-in commands she must not use instead of her own.

## 0.22.6

### Fixed, found testing live
- **Volume changes what's playing in your room.** Without a satellite to go by, she uses the room you're in; a Music Assistant player without a room counts as in its speaker's room. She no longer fills in a speaker you didn't name (she turned down an idle "Bedroom speaker" while the music played on the Xiaomi).

## 0.22.5

### Fixed, found testing live
- **"Next" skips one song.** When one Music Assistant queue plays on several speakers (a group, or the same speaker seen through Cast and Music Assistant, even under different names), next and previous now go once, to the Music Assistant player, instead of once per speaker.
- **Mute doesn't ask "which one?"** when every speaker in the room plays the same song; it only asks when different things are playing.

## 0.22.4

### Fixed, found testing live
- **Media control uses her own tool.** Her model sometimes reached for Home Assistant's built-in pause and unpause instead, picked the wrong speaker (an idle soundbar) and claimed it worked. The media tool now says to use it, never the built-in media intents, and her instructions say the same.
- **Music Assistant players without a room.** Music Assistant's player for a speaker often has no room, while the speaker's own Cast player does. A player with no room now takes the room of the player with the same name, and the two count as one speaker: the command goes once, to Music Assistant.
- **She may ask when a tool calls for it** ("which one?", "shall I ring it?"). Her instructions used to forbid ending on a question.

## 0.22.3

### Welcome light, the way it should be
- **Waits for the room.** A welcome light in a room with a presence, occupancy or motion sensor goes on when that sensor sees you (within 10 minutes of coming home), so the bedroom strip comes on as you walk in, not while you're still at the front door. A room without a sensor gets it straight away, as before.
- **Left alone when another light in its room is already on.**
- **Warm on colour lights too.** A light without colour temperature (an RGB strip) gets a warm orange instead of whatever colour it last had.

## 0.22.2

### Better web search
- **One retry with a simpler question** when the search agent finds nothing ("What time does the library open on Monday?" becomes "library open on Monday"), as the old Search the web script did.
- **Date and source named.** A search agent that answers as "date | source | answer" gets its parts passed on separately, so she can say where it came from. `found: false` when there really is nothing, so she says so instead of guessing.

## 0.22.1

### New
- **An icon.** Her optic, original artwork, shown on the integration and in HACS (read from the integration itself by recent Home Assistant versions, such as 2026.11).

### Fixed
- **She read the find tool's hint aloud** ("Tell them where, then ask whether to ring it"). The tools now return plain data (`can_ring`, `which`); what to do with it is in their descriptions.

## 0.22.0

### New: GLaDOS optional
- **Character** (Brain): *GLaDOS* (as before), *Plain* or *Custom*.
  - **Plain:** a friendly, no-nonsense assistant. Her fixed lines (CO2, fire risk, birthdays, comfort offers, the all-clear) are said as the plain facts; her jokes, the remark after the Announcer, the idle remark and the morning remark are left out.
  - **Custom:** describe a personality in **Custom character** ("a polite English butler"), and her chat replies, announcements and fixed lines are all said in it.
  - Safety warnings stay plain and clear in every character. With **Add her personality** off, your chat agent's own prompt still decides, as before.
- **The Announcer** (Voices) can be switched off. The main character then says the facts itself, without "Attention" and "Thank you", in one turn with one chime pair. Alarms and safety warnings follow it too.

### Media control, the rest of the old automation
- **Mute and unmute** in the room you're in.
- **A TV on an HDMI input** (a streaming box on it) is paused, resumed and skipped through that box's remote in the same room.
- **Two things playing** and you say "next" or "mute": she asks which one. TVs that say "on" while showing something count as playing.

## 0.21.0

### New
- **Her labels are made for you.** At setup GLaDOS adds all her labels to Home Assistant (GLaDOS, GLaDOS speaker, GLaDOS ring, quiet, own chime, heating, cooling, left on, fire risk, appliance, welcome, bedroom), each with an icon and a line on what it does. Only missing ones are made; one you renamed, recoloured or deleted is left alone.
- **GLaDOS speaker.** A room with more than one voice satellite: label the one she should speak on.
- **Where's my phone, and ringing it.** "Where's my phone?" gives the room (Bermuda or any room sensor for it), or home or away and when it was last seen, then she asks whether to ring it. Works for anything findable: keys, a backpack, the dog's tag, someone else's phone ("where's Alex's phone"). It rings with, in this order: a button or script labelled **GLaDOS ring**, its **Play sound** button (Google Find My Device, iCloud, tag integrations), or for a phone the Home Assistant app, loud even on silent.

## 0.20.0

### New: her brain out of the box
- **Set up a local brain for me.** The first GLaDOS setup screen now offers to do the whole brain for you: it finds an Ollama server (one Home Assistant already knows, this machine, or homeassistant.local; or you type the address), downloads Qwen3 8B once (about 5 GB, with a progress bar), makes her own `glados` model from it with the settings she was tuned with (a cap on reply length and a penalty on repeating herself, so she can't loop), adds the Ollama integration and a "GLaDOS brain" agent with Assist and her tools switched on, and picks it. A server that already has a `glados…` model keeps it. **Use an agent I already have** is still there for OpenAI, Gemini, Anthropic or your own Ollama agent.

### Changed
- **A chime around each speaker's turn**, as the facility does it: the Announcer, then GLaDOS, is now *in, Announcer, out, in, GLaDOS, out* instead of one pair around both. A birthday stays *in, song, GLaDOS, out*.

### Fixed
- **Media control skips one song, not two.** A speaker that shows up as two players (Cast and Music Assistant on the same device) or a group with its members got "next" twice. Now one player per speaker, Music Assistant first.

## 0.19.0

### New: she looks after the house herself, not only remarks
- **Fire risk: what happens at the limit, per device.** Each `glados_fire_risk` device gets a **Fire risk \<name\>** select: *Warn, then switch off* (default), *Warn only*, or *Switch off straight away*. **Fire risk: switch off after the warning** (Warnings, default 10 min) is the grace. The phones are told when she switches something off. Before, a warned soldering iron could stay on forever.
- **Heating off with a window open.** **Heating off with a window open after** (Warnings, 0 = only remark, as before): a window open that long while the room's heating or cooling runs, and she switches it off. When every window in the room is shut she puts it back the way it was (hvac mode or on), unless someone changed it meanwhile. Works with the air warnings off too.
- **Away shutdown.** **Switch off when nobody comes back after** (Warnings, 0 = never): still nobody home that long after the "You left something on" push, and nobody pressed the button. She then switches the `glados_left_on` things and `glados` lights off herself and tells the phones.
- **Welcome light.** Lights labelled `glados_welcome` that are off go on dim and warm when someone comes home after sunset (away 10 minutes or more). That's the lights in the room they arrive in, or else all of them. **Welcome light** (Days, default 30 %, 0 = off). Independent of Welcome home.
- **Satellites quieter at night.** **Satellites at night** (Voices, 0 = off) with **Night from** / **Night until** (23:00–07:00): the speaker of every voice satellite goes down to that volume if louder. In the morning it goes back to its own day volume, unless someone changed it in the night.

## 0.18.0

### New: fewer Assist automations needed
A fresh Home Assistant with GLaDOS now handles these without any `assist:` automations:

- **Weather by voice.** "What's the weather", "will it rain tomorrow", "do I need a coat": today or tomorrow from any weather entity (a `glados` labelled one first), with the high, low and one clothing tip.
- **Web search, optional.** New **Search agent** setting (Brain): pick a conversation agent that can search the web, such as Google Gemini with search on. She passes anything current to it (news, opening hours, prices) and says the answer herself. Empty: no search tool.
- **Media in the room you're in.** "Pause", "resume", "next song", "stop the music": the players in the room the request came from (the satellite's area, else where the person is), or a device you name. Resume brings back exactly what she paused there within 2 hours. Only players that support the action are touched.

## 0.17.0

### New
- **A switch per add-on.** Every installed add-on gets an **Add-on \<name\>** switch on the GLaDOS device, made automatically, also for one installed later. Off: its tools, instructions, briefing lines and background job are all left out, without uninstalling anything. The choice is kept across restarts. An add-on that is uninstalled or not loaded shows as unavailable.

## 0.16.0

### Changed
- **The Announcer does the morning.** The wake-up is the facility's report, in its own format: how long you were in suspension, the time, today's appointments, the weather, and anything that changes plans (a delivery, replacement buses, a leave time), then "Please proceed to your day." GLaDOS doesn't do mornings. She adds one remark only when something is worth it: a short night (under 6 hours), an appointment, rain, snow or storm, a delivery, buses, an alarm that's too late. **GLaDOS in the morning** (Days and nights): *when it matters*, *always*, or *never*.

### New
- **Lives here, from the profile.** A person profile's `lives_here` decides whether someone is an occupant. Without one, it's anyone with a phone or a login, as before. **Not people** still always wins.
- **Renaming a person keeps everything.** person.sam becoming person.kim moves their sleep log, memories and their own entities (leave time, routine, sleep goal, bedtime) to the new name instead of starting over.

### Fixed
- **The idle remark no longer reads her notes aloud** ("Their permanent file says…"). The notes she's given are now short notes rather than sentences, and any sentence of a reply that repeats them is cut.

## 0.15.0

### New: person profiles
GLaDOS reads what a profile puts on a person entity (such as the Person Profiles integration), live and only what each person shares. Without one, everything works as before.

- **Names:** she calls people by their `preferred_name`, and knows them by every name (`nicknames`, the entity name), for calendars, reminders and birthdays. This replaces the Birthday names setting.
- **Pronouns:** used when she talks about someone ("Please congratulate him"), and each occupant's are in her instructions ("Robin (he/him)").
- **Birthday and age:** from `birthday`, as since 0.14.
- **Bedtime:** with no phone alarm, a profile's `wake_time` sets the bedtime (wake time minus sleep goal, stepped as usual). A profile's `bedtime` is their usual bedtime unless they set their own in GLaDOS.
- **Comfort:** offers to heat or cool around the `preferred_temperature` of whoever is in the room.
- **Pushes** go to a profile's `notify_entity` first.
- **Her model knows** each person's diet, allergies, intolerances, dislikes, favourite foods and music, so a recipe or a playlist fits who asked.

## 0.14.3

- "Your last three decisions were made on this air" now also comes with stale air and ignored reminders, not only at critical levels.

## 0.14.2

- **Neurotoxin, in character.** An ignored CO2 reminder gets the offer: "If I'd known you wanted to suffocate, I would have gladly warmed up the neurotoxin. It's faster. And it smells nicer."

## 0.14.1

- **Birthdays: the chime, not the Announcer.** For the birthday person it's the beep, then the song, then GLaDOS straight after it, with no second beep. The Announcer is only for the rest of the house: the notice when they wake up.

## 0.14.0

### New
- **Calendar events, before they start.** Every timed event on any calendar gets a heads-up, **Event heads-up** minutes before (15). An event with a location gets **Travel to events** more (30) and is said as time to leave. Home Assistant can't see Google Calendar's own reminder times, so an event can carry its own in its title or description: "remind 30m", "remind 1h, 15m" (both), "herinner 10 min", "⏰ 45", or "no reminder". An event on someone's own calendar (its name has theirs) goes to them, in their room, or to their phone when they're out. Shared calendars go to whoever is home. All-day events and deliveries stay in the briefings.
- **Tomorrow at bedtime.** The "bedtime in an hour" nudge names tomorrow's appointments: "Tomorrow: Doctor at 10:00." With **Tomorrow at bedtime** off, only events that ask ("remind night before").
- **Birthdays, properly.** (The birthday order changed in 0.14.1.) With a birthday on the person (any of `birthday`, `birth_date`, `date_of_birth` on the person entity, such as from a profile integration), she knows the day without a calendar and says the age, with a remark about it. When someone else in the house wakes up on your birthday, the Announcer tells them first.
- **Neurotoxin.** CO2 reminders that are being ignored can now get the neurotoxin, as an offer.
- **docs/VOICE.md**: how her lines and the Announcer's are written, with links to the original voice lines.

## 0.13.0

### Better to live with
- **She speaks only where someone surely is.** Unprompted lines (reminders, notices, nudges) go to a room only when a presence or motion sensor there sees someone, or a room tracker such as Bermuda has kept a person there for **Room settles after** (90 seconds). Optionally, their device must also be within **Near a scanner within** metres (off by default, since Bermuda's distance is often noisy). A guess that flips between floors while you're on the stairs no longer gets a speech in the attic. When she isn't sure, reminders and leave times go to the phone as before. Alarms and the safety alarm always sound. A home with neither presence sensors nor room trackers works as before. **Only speak where someone surely is** in Voices and sounds turns it off.
- A fire-risk warning tries the device's own room first, then wherever people are, before switching the device off.

## 0.12.0

### New: sleep coach
- **A sleep log per person.** Each night she notes when someone goes down (their phone on the charger, or now also a bed sensor in their room with the lights off) and when they get up (the morning greeting). 30 nights, kept in her own memory: no helper, and Home Assistant forgetting after 10 days doesn't matter.
- **A late bedtime walks back.** When this week's nights started later than the real bedtime (alarm minus sleep goal), the bedtime she nudges towards is 15 minutes earlier than the habit, never earlier than the real one and never past last call. Keep it and it moves another 15 minutes. A 2 a.m. habit becomes 8 hours instead of nudges nobody follows. **Walk a late bedtime back** in Days and nights; off means always the real bedtime.
- **The morning says how it went.** "You have been in suspension for 6 hours and 30 minutes. Weekly average: 6 hours and 5 minutes. Tonight's bedtime is 01:30. The target remains 23:30." This needs three nights in the log.
- The Bedtime sensor shows the stepped bedtime, with the real one as its `target` attribute. Anything using the sensor (a bed warmer, notifications) follows the step.

## 0.11.1

### New
- **The music goes down while she listens or speaks.** When a voice satellite starts listening, thinking or answering (you talking to it, or GLaDOS announcing), every speaker playing in its room goes down to **Lower music to** (Voices and sounds, 10% by default; 0 turns it off). When the room's satellites are idle again, each speaker gets its own volume back, unless you changed it meanwhile. It works for any room, satellite and speaker, with nothing to list. It leaves alone the satellite's own speaker, speaker groups, muted speakers, and anything already quieter.

### Fixed
- Settings from earlier versions (0.9.7's "Stays sometimes") are dropped when GLaDOS loads.

## 0.11.0

The last automations from before the integration, now part of GLaDOS for any home.

### New
- **Safety alarm.** Smoke, gas, carbon monoxide, a water leak, or any "safety" sensor. No label needed. The Announcer warns on every speaker, past every quiet rule (in bed, Do Not Disturb, quiet mode), in fixed, direct words, and every occupant's phone gets it. Smoke, gas and CO repeat every minute (up to 15 times), a leak every 10 minutes (up to 6). Then GLaDOS gives the all-clear.
- **Fire risks.** Label anything dangerous when forgotten `glados_fire_risk`: a soldering iron, a space heater, hair straighteners. Each gets its own **Fire risk limit \<device\>** (45 minutes to start; set each one), running separately. Past its limit she warns once in its room. At night, or when she must stay quiet, she switches it off and tells the phones. Labelling or unlabelling a device adds or removes its limit by itself.
- **You left something on.** Nobody home for 5 minutes, and no presence sensor sees anyone: a push with what is still on (`glados_left_on`, `glados` lights) and which windows are open, with a **Switch it all off** button that works for two hours.
- **3D printers** finishing or failing are said like the other appliances, with the job's name: any `…print_status` sensor.

All three can be turned off under Warnings.

## 0.10.2

### Fixed
- **GLaDOS's reply after the Announcer was swallowed on some speakers.** An Android display running a voice app (an Echo Show with a custom ROM) reports an announcement as done before it has finished playing, so her line was sent while the Announcer was still talking, and lost. She now waits until the speaker stops "responding", for up to a minute. That covers every kind of satellite.

### Better to live with
- **CO2 reminders have a limit.** New in Warnings: **CO2 reminders at most** (2 by default). After that she's quiet until the air has been fresh again. A rise to critical is always said.
- **"I know, I'm keeping the window closed."** New tool: stops the CO2 reminders for that room until its air has been fresh again.

## 0.10.1

- **Add-ons can add to the briefing.** New in the add-on interface (`API_VERSION = 2`): `Addon.briefing`, plain facts for the morning and bedtime briefing. GLaDOS trains 0.2.0 uses it for replacement buses. An add-on whose facts fail is left out, and the briefing carries on.
- The morning and bedtime briefing count a replacement bus on the train route as something that matters, since it makes the trip longer.
- Every heater-fiddling line names the device.

## 0.10.0

### New: habits
- **The heater on, off, on.** The same heater or air conditioner switched on three times within an hour gets one remark ("On, off, on. The heater has no idea what you want either."). At most every two hours. Since you just touched it, the speaking hours don't apply.
- **A whole day in bed.** Awake in bed after noon for 90 minutes or more gets a remark after noon, mid-afternoon and early evening, each drier than the last. Awake means a light on, something playing, or your phone off the charger. In bed with none of those is a nap, or being ill, and she leaves you alone. Nothing after 21:00, when bed is just evening. It needs a bed sensor: any occupancy or presence sensor with "bed" in its name, in the room or with no room.

Both are per room and per device, for any number of rooms, heaters and beds. They can be turned off with the comfort offers and the facility notices.

## 0.9.9

- **Heating the outdoors** also covers a heater or air conditioner with no room assigned, for rooms that have none of their own (as the comfort offers already do).

## 0.9.8

### New
- **Heating the outdoors.** A heater or the air conditioning switched on in a room with a window open (or the window opened with it running) gets one remark from GLaDOS. It uses devices in that room: climate entities, and anything labelled `glados_heating` or `glados_cooling`. It's said once per occurrence, even outside the speaking hours (you just did it, so you're awake), never to someone in bed.

### Fixed
- **The "in suspension for" line came back.** Going to bed was noted when *any* of your devices went on a wireless charger, so a watch on its pad all evening hid the phone going down. Only phones (devices with an alarm sensor) count now.
- **A feature waiting to speak no longer fills her history.** The open-window warning outside speaking hours tried every 30 seconds and logged each try. The same held-back line is now one entry, and **Last announcement** shows what she last *said*, with why she's quiet now in `quiet_now`.

### Changed
- **"Stays sometimes" is gone.** Everything already follows who is home, so a visitor list only added upkeep. Only **Not people** (a tablet, a guest login) remains.

## 0.9.7

### Changed
- **New people count automatically.** 0.9.6's "People who live here" list would have left every new roommate out until someone remembered to add them. It's replaced by two lists for the exceptions:
  - **Not people:** a wall tablet, a guest login. Everyone else with a phone or a login is looked after from the day their person is made.
  - **Stays sometimes:** a partner, a friend who visits weekly or monthly. While they're here they get everything (bedtime, greeting, leave time). While they're away nothing is said about them, and she calls them a visitor, not an occupant. Coming back gets a "kept your room" welcome instead of "you were away for 12 days".
- A long absence is said in days ("away for 3 days"), not hours.

## 0.9.6

Everything per person, for homes with more than one.

### New
- **Sleep goal <name>** and **Usual bedtime <name>** entities for every occupant, next to their leave time and morning routine. They start at the house settings, which stay as the default. Set someone's own to give them their own bedtime.
- (Replaced in 0.9.7 by **Not people** and **Stays sometimes**.)

### Better to live with
- **"Add it to my calendar"** goes to the speaker's own calendar: one whose name or id has their name in it ("Kim's calendar", `calendar.morgan`). Otherwise the `glados`-labelled one.

## 0.9.5

### Better to live with
- **Never woken for a charger.** The phone push comes only in the first 45 minutes after getting into bed, never later in the night. A phone that dies overnight is what the backup alarm is for.
- **Keep other devices charged.** New in Days and nights: **Keep charged** (battery sensors of a laptop, tablet, headset) and **Charge below** (40% by default). At bedtime she says one that is low and off the charger. A device that is one of someone's tracked devices is theirs and is mentioned only to them. A shared one goes to anyone.
- Charging is recognised the same way for every device: a charger attached, the battery saying charging or full (Android, iOS, macOS), or a charging sensor on. A battery held at 80% doesn't count as "not charging".

## 0.9.4

### Better to live with
- **A shorter morning.** The weather is said in words and only when it matters: rain, windy or stormy, snow, sunscreen weather, plus one temperature. No more wind speeds or millimetres of rain on waking. The greeting keeps to two or three short sentences.
- **Bed without the charger gets one push.** In bed (or the bedroom dark) at night, with the phone off the charger for 10 minutes and under 60 percent, the phone gets one notification, mentioning the morning alarm it holds. She never speaks in bed. The bedtime and last-call nudges also say it.
- **A flaky wireless pad isn't "not charging".** Pads flicker for seconds when a phone is put down, and a full or adaptive-charging phone reports "not charging" while on the pad. Only a charger gone for minutes counts.
- **`glados.greet` takes a `satellite`**, so you can test the morning greeting and the birthday song on a chosen speaker instead of the one in your room.
- **An offline CO2 sensor is said, not guessed.** Live house now says "CO2 sensor offline" for a room whose CO2 sensor isn't answering, so she stops calling the air normal on no data.

## 0.9.3

### Fixed
- **A room's temperature is the room's.** With no sensor labelled `glados`, she took the first temperature sensor in the area, which could be a smart display's CPU ("the bedroom is 43 degrees"). She now skips sensors that measure a device (CPU, printer bed, battery, diagnostic sensors) and readings no room could have. A `glados`-labelled sensor still always wins.

### Better to live with
- **Live house shows humidity** next to temperature and CO2, so "it feels stuffy" gets a real answer. The weather line uses a weather entity labelled `glados` when there is one, and its own wind unit.

## 0.9.2

### Better to live with
- **Pick sounds and voices instead of typing them.** The beeps and the birthday song use Home Assistant's media picker (browse your media folder), and the Announcer voice is a dropdown of every voice your text-to-speech engines offer. Typed values still work.
- The Announcer voice can carry its language (`tts.piper:announcer:en_GB`); it used to always be en_US.
- README: **Open in HACS** and **Add integration** buttons.

## 0.9.1

### Fixed
- **She no longer fills in things nobody said.** An evaluation against the real model found that "I have to leave at 7:45 on Monday" set the leave time for someone else, "wake me at 7:30" picked the speaker instead of the phone, and "remember that I hate olives" saved the mushrooms already in the file. Fields are now named for what they mean (`someone_else`, `new_fact`), and a morning alarm always includes the phone.
- **`tools/eval_model.py`**: test a model against your Ollama before switching. Results in [docs/MODELS.md](docs/MODELS.md): stay on the tuned Qwen3 8B.

## 0.9.0

Everything since 0.7.0 in one release.

### New
- **"The washing machine is done."** Label a power sensor `glados_appliance`. When it has run for ten minutes and then goes idle, the Announcer says the cycle is complete and how long it took, with a GLaDOS remark; nobody home, the phones. A pause mid-cycle or a kettle is not a cycle. Setting: **Appliance notices**.
- **Deliveries.** Delivery calendars (labelled `glados_deliveries`, or named like PostNL, DHL, parcel) are mentioned in the welcome home: "A delivery is due today". The morning briefing already includes them.
- **Add-ons.** GLaDOS works on her own; anything that needs another integration becomes an add-on: its own integration and repository, with `glados` as a dependency. Add-ons register tools, lines for her instructions and background jobs through `custom_components.glados.addon`, and speak through her announcer, quiet rules and voices. See [docs/ADDONS.md](docs/ADDONS.md).
- **Leave-time reminders in the integration.** For each person with a `leave_home_<person>` helper, while they are home: a heads-up before (**Leave heads-up**, 15 minutes, with the outside temperature), then "leave now" at the time, by the Announcer in their room, with one GLaDOS remark. New: "leave now" also says what is still on (`glados_left_on`) and which windows and doors are open. Asleep or on Do Not Disturb: their phone. A minute missed during a restart is caught up, up to five minutes late.

- **Mornings in the integration.** Between 20:00 and 05:00, a phone going on a wireless charger notes when someone fell asleep. A morning alarm (a phone's next alarm, or an alarm clock's alarm-ringing sensor) fades on the lights labelled `glados_wakeup` while it's dark, sets a leave time (alarm plus their morning routine) if none is set for today, and once they're out of bed she greets them: the Announcer's "you have been in suspension for 7 hours and 33 minutes", then GLaDOS with the morning briefing. No alarm: the first time a light labelled `glados` goes on in their room. On their birthday: the **Birthday song**, then a fixed birthday line with their first commitment. Once per person per day. Settings: **Morning greeting**, **Birthday song**, **Birthday names** (such as `morgan: Robin`). `glados.greet` tests it, `pretend_birthday` too.
- **Bedtime per person.** Each person's bedtime is their next morning alarm minus the **Sleep goal** (8 hours); without an alarm, the **Usual bedtime** if set. Last call is the alarm minus the **Minimum sleep** (6 hours). In their own room: an hour before (bedtime plus the one thing that matters for tomorrow, from the briefing), at bedtime, and the Announcer's last call when the lights are still on. Never for someone in bed or in the dark. New sensors per person: **Bedtime <name>** and **Last call <name>**, for dashboards.
- **Her own initiative,** a new settings section. **Comfort offers:** someone settled in a room that's too cold (16) or warm (25) with its heater or cooler off: she asks out loud whether to switch it on and listens for yes or no; a no holds for the day, a yes for three hours, and she sometimes "misspeaks" about neurotoxin. **Facility notices:** rare and true (move after three hours in one room; a coat in the cold), at most one every three days, plus once a night an hour past someone's bedtime with the lights on. **Idle remark:** once a day, one unprompted remark about something real in the room. Questions and replies are fixed set pieces; the idle remark stays improvised so it's fresh.
- **Welcome home.** Back after at least an hour away: the Announcer says how long you were gone, the reminders that came due while you were out, and what is still on or open, then one GLaDOS remark. A quick trip gets nothing. Setting: **Welcome home**.
- **The live house in her instructions.** A short summary worked out in Python with every request: who is home and where, each room's temperature and CO2, open windows, the weather, alarms, leave times and the next calendar items, capped in size. Replaces the long live-list template in a chat agent's own prompt. Settings: **Live house summary** and **House notes** (what only your house knows: pets, nicknames, habits).
- **Quiet mode.** "Be quiet for an hour", "no announcements until 3", "you can talk again", or the **Quiet mode** switch on her device. No unprompted speech meanwhile; reminders still reach the phone and alarms still ring. By voice it ends by itself.
- **"What did you say?"** She repeats the last announcement, with when and where.
- **The first add-on: [GLaDOS trains](https://github.com/vibribbonee/ha-glados-trains).** Its own repository and HACS install.

### To do when installing
- Turn off `automation.glados_time_to_leave`, or it is said twice.
- Turn off `automation.glados_good_morning` and `automation.glados_notes_when_you_go_to_sleep`; set **Birthday song** to your song and **Birthday names** from `input_text.glados_birthday_names`.
- Turn off `automation.glados_offers_heating_or_cooling`, `automation.glados_idle_remark` and `automation.glados_facility_notices`; carry over `input_number.glados_cold_below`, `glados_warm_above` and `glados_settled_after_minutes`.
- In `automation.bedroom_bedtime_nudge`, remove the "GLaDOS says the nudge in the room" step (her bedtime nudges replace it); set **Sleep goal**, **Minimum sleep** and **Usual bedtime** from `input_number.sleep_goal`, `input_number.minimum_sleep` and `input_datetime.target_bedtime`.
- Shrink GLaDOS Extended's prompt: drop its live-list template (the Live house summary replaces it) and move the house-specific lines (Rex, keys, Utrecht) to **House notes**.
- After installing GLaDOS trains: turn off `automation.glados_train_reminders` and hide `script.set_train_reminder` from her.

## 0.7.0

One release instead of many small ones, so the house restarts once.

### New
- **Reminders are read out by the integration.** Every to-do with a due time on a person's own list (`todo.<person>_s_list`) or the shared To-do list is said when it comes due, by the Announcer in the room that person is in, with their name when more people are home. Away, or when it can't be said: their phone. Voice reminders are ticked off once delivered. Setting: **Read out reminders** (on).
- **Nothing is lost overnight.** A reminder that comes due while someone sleeps goes to their phone quietly *and* is kept: the first time that room is awake, the Announcer says what came due in the night, with the times.
- **A reminder missed during a restart is still said**, up to an hour late. The old automation only caught the exact minute.
- **The bedtime and morning briefing in Python.** Tomorrow at bedtime, or the rest of today in the morning: the calendar, each person's alarm and whether it's early enough (their morning routine before the first commitment, half an hour more when it has a location), leave times and when to be up, phones that won't last the night, the bedtime sensor and the weather. She picks the two or three that matter and says them. Her **Briefing** tool returns only that line; `glados.briefing` gives automations the facts (`plain: true`) or both. New setting: **Bedtime sensor** (optional).

### Better to live with
- **Everyone gets their own, no helpers needed.** GLaDOS creates **Leave home \<name\>** and **Morning routine \<name\>** for every person with a phone or login; your own `leave_home_<person>` and `morning_routine_<person>` helpers keep working and win. Someone who moves in gets theirs at once (she reloads when a person is added or removed).
- **Only real occupants.** Person entities without a phone or login (a wall tablet, "Guest") are no longer named in her personality or given bedtimes.
- **Rooms without Bermuda.** When only one person is home and only one room shows presence, that's their room.
- **Bedrooms in any language.** Label an area `glados_bedroom`.
- **Settings in sections.** Configure now has five collapsible groups (Brain; Voices and sounds; Air and window warnings; Reminders, alarms and leaving; Mornings and bedtime) instead of one long form. Only Brain is open.
- **Last announcement sensor.** What she last said unprompted, or "Quiet: someone is in bed" and the like, with the last ten in its attributes. When she stays quiet, you can see why.
- **Diagnostics.** Download them from the integration page: settings, add-ons, recent announcements, alarms, held reminders and any feature errors.
- **One heartbeat.** Her background features run in turn on one timer; one that fails is logged once and the others carry on. A slow beat (a busy voice agent) is never piled up.

### Fixed
- **Nobody home, nobody spoken to.** With everyone out, she no longer announces to an empty house because a pet set off a presence sensor; it goes to the phones. Alarms still ring.
- **A reload loses nothing.** Changing a setting right after setting an alarm or quiet mode reloads GLaDOS; her memory is now written out first, so nothing from the last few seconds is lost. Found by simulating a reload mid-day.
- **Her memory stays small.** Bookkeeping notes (what was said when, per reminder, window, leave time) are forgotten after two weeks; the permanent file and alarms are kept.
- **A guest is not an occupant anywhere.** A Guest or Tablet person at home is no longer briefed ("Guest has no alarm set") or counted as a second person.
- **A voice agent that fails or hangs no longer stops anything.** Any failure, and anything over 30 seconds (a laptop asleep), falls back to the plain facts, so the morning greeting and bedtime nudges are still said. Found by simulating a whole day through the heartbeat.
- Announcements take turns, so she never talks over herself.
- Cleaned up with a linter (unused imports, unclear logic); action icons added.
- Settings: a section left out of a settings change keeps its values instead of falling back to the defaults.
- Leave times read back in local time.
- An announcement for someone known to be awake (a bedtime nudge) is no longer silenced by the "before an alarm, people may be asleep" rule.
- **GLaDOS's chime-in no longer reads her instructions aloud.** The Announcer's line now goes to her as the fact, the extra instruction stays short, a reply that repeats the instruction is dropped (the Announcer stands alone), and a reply that opens by repeating the Announcer is trimmed.
- **Every phone alarm gets the room backup.** "On my phone, with a backup" stored no backup when the model chose "phone", and she then said there was one.

### To do when installing
- Turn off `automation.glados_reminders`, or reminders are said twice.
- Set **Bedtime sensor** to `sensor.bedtime_target`.
- Hide `script.glados_bedtime_briefing` from her (her Briefing tool replaces it) and turn that script into a wrapper around `glados.briefing`, so the bedtime nudge, Bedroom all off and the morning greeting keep working.

## 0.6.0
- **Alarms.** A morning alarm goes on the person's phone, with a backup on the room's speaker that rings only when the phone alarm failed: it never showed up on the phone, the phone is off or flat, or it wasn't dismissed within **Alarm backup after** (10 minutes). Other alarms ring on the speaker. Speaker alarms repeat three times and stop once the room looks awake, or on "stop" / "snooze".
- **Who's asking comes from the room**: the person in the speaker's room, for reminders, leave times and alarms.

## 0.5.1
- Leaving check ignores door and window sensors that are in no room and not labelled `glados`.

## 0.5.0
- **Set alarm, broadcast, leaving check** tools.
- CO2 removed from the facility notices; the air warnings cover it.

## 0.4.1
- **Window warnings**: open in the cold for 20 minutes, fresh again after a CO2 warning, and windows in empty rooms told to whoever is home. **Cold outside below** setting.

## 0.4.0
- **CO2 warnings** in the integration: Announcer then GLaDOS, GLaDOS alone, or off; a reminder while the air stays bad.

## 0.3.x
- Test announcement button and service; announce on a chosen satellite.
- CO2 set pieces: fixed Announcer and GLaDOS lines per air level.
- **Set volume** follows the sound: a TV that plays through a soundbar changes the soundbar.
- Her tool instructions: report only what a tool returned; three words when told to be quiet; never end on a question.

## 0.3.0
- Her own tools as an LLM API: reminders, leave times, add to calendar, upcoming events, permanent file. Dates worked out in Python.

## 0.2.0
- Works in any home: setup asks only for a chat agent; her personality ships with the integration.

## 0.1.0
- Core services, and the GLaDOS conversation agent that cleans every reply for speech.

## Done in Home Assistant itself (no restart)

27 November:
- `automation.tv_wake_on_turn_on`: lets HA turn the LG TV on with Wake-on-LAN. On the TV, turn on **Mobile TV On** / **Turn on via Wi-Fi**.
- Hidden from her: `script.kiosk_satellite_alarms` (set alarm replaces it), `script.get_room_climate` (her live list has the climate), `script.get_assistant_spoken_name`, the five unavailable ALPSTUGA sensors, and the Google TV remote entity.
- Hidden from her earlier: the five scripts her own tools replace (set reminder, set leave time, add to calendar, upcoming events, note in permanent file).
- `automation.glados_fresh_air_and_windows` turned off; CO2 taken out of `automation.glados_facility_notices`.
