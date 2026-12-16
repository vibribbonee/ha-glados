"""Constants for the GLaDOS integration."""

from __future__ import annotations

DOMAIN = "glados"

# Services
SERVICE_CLEAN_TEXT = "clean_text"
SERVICE_SAY = "say"
SERVICE_ANNOUNCE = "announce"
SERVICE_ROOM_CONTEXT = "room_context"
SERVICE_REMEMBER = "remember"
SERVICE_RECALL = "recall"
SERVICE_WHO = "who"
SERVICE_TEST_ANNOUNCEMENT = "test_announcement"
SERVICE_BRIEFING = "briefing"
SERVICE_GREET = "greet"

# Service fields
ATTR_TEXT = "text"
ATTR_FACTS = "facts"
ATTR_TASK = "task"
ATTR_REQUEST = "request"
ATTR_AREA = "area"
ATTR_IGNORE_SCHEDULE = "ignore_schedule"
ATTR_ANYWHERE = "anywhere"
ATTR_VOICE = "voice"
ATTR_GLADOS_AFTER = "glados_after"
ATTR_KEY = "key"
ATTR_VALUE = "value"
ATTR_PERSON = "person"
ATTR_SATELLITE = "satellite"
ATTR_CO2 = "co2"
ATTR_STYLE = "style"
ATTR_REMINDER = "reminder"
ATTR_MORNING = "morning"
ATTR_PLAIN = "plain"
ATTR_PRETEND_BIRTHDAY = "pretend_birthday"

VOICE_GLADOS = "glados"
VOICE_ANNOUNCER = "announcer"

# Options. Every one may be empty, so any home can start with only a chat agent.
CONF_CHAT_AGENT = "chat_agent"  # answers when you talk to her
CONF_WEEKLY_REPORT = "weekly_report"  # Sunday evening: the week's test results
CONF_PERSONALITY = "personality"  # send her persona as an extra system prompt
CONF_CHARACTER = "character"  # glados, ship, butler, plain or custom
CONF_CUSTOM_CHARACTER = "custom_character"  # the custom personality, in your words
CONF_TEASING = "teasing"  # auto, full or gentle
CONF_LANGUAGE = "language"  # the language she speaks; empty: that of her voice
CONF_CLOCK = "clock"  # auto, 24 or 12
CONF_ANNOUNCER = "announcer"  # the facility Announcer reads facts; off: the main character does
CHARACTER_GLADOS, CHARACTER_PLAIN, CHARACTER_CUSTOM = "glados", "plain", "custom"
CONF_HOME_TOWN = "home_town"
CONF_HOUSE_NOTES = "house_notes"  # what only this house knows: pets, nicknames, habits
CONF_LIVE_HOUSE = "live_house"  # the live house summary in her tool instructions
CONF_ROOM_DEVICES = "room_devices"  # the devices in the room spoken to, in her instructions
CONF_OWN_CONTROL = "own_control"  # she operates devices herself (the Assist API can go)
CONF_VOICE_AGENT = "voice_agent"  # rewrites announcements; empty: the chat agent
CONF_BACKUP_AGENTS = "backup_agents"  # chat agents to use, in order, when the chat agent is down
CONF_SWITCH_VOICE = "switch_voice"  # move a satellite off a voice assistant with a part down
CONF_BACKUP_PIPELINE = "backup_pipeline"  # the voice assistant to move to; empty: one that works
CONF_CORE_NOTICES = "core_notices"  # say when her main systems go down, and are back
CONF_SEARCH_AGENT = "search_agent"  # an agent with web search; empty: no search tool
CONF_ANNOUNCER_VOICE = "announcer_voice"  # "tts.engine:voice"; empty: her own voice
CONF_BEEP_IN = "beep_in"
CONF_BEEP_OUT = "beep_out"
CONF_SCHEDULE = "speaking_schedule"  # a schedule entity; empty: any time
CONF_ROUTINE_MINUTES = "routine_minutes"
CONF_CO2_ALERTS = "co2_alerts"  # announcer, glados or off
CONF_CO2_REMINDER = "co2_reminder_minutes"  # 0: no reminder
CONF_CO2_REPEATS = "co2_max_reminders"  # reminders per stuffy spell
CONF_QUIET_WHILE = "quiet_while"  # entities: while one is on, no optional talk in its room
CONF_FOCUS_WHILE = "focus_while"  # entities: while one is on, only important things there
CONF_NEAR_ONLY = "speak_when_near"  # unprompted only where someone surely is
CONF_SETTLE = "room_settle_seconds"  # a tracked room must hold this long
CONF_NEAR_METRES = "near_metres"  # and the device be this close to a scanner; 0: any
CONF_DUCK = "duck_volume"  # percent the music goes down to while a satellite talks; 0: off
CONF_SAFETY = "safety_alarm"  # smoke, gas, carbon monoxide, water leak
CONF_FIRE_RISK = "fire_risk"  # glados_fire_risk devices left on too long
CONF_LEFT_ON = "left_on_push"  # nobody home and something is still on
CONF_FIRE_GRACE = "fire_risk_grace"  # minutes after the warning before she switches it off
CONF_AWAY_OFF = "away_shutdown"  # minutes after the left-on push before she switches off; 0: never
CONF_AWAY_COMFORT = "away_comfort_off"  # the same for heaters, AC and fans, sooner; 0: with the rest
CONF_DEVICE_HEALTH = "device_health"  # a push when a safety sensor or satellite goes quiet
CONF_OFFLINE_MINUTES = "offline_minutes"  # offline this long before the push
CONF_BED_WARM_ABOVE = "bed_warm_above"  # a bed warmer switched on in a room at least this warm: said
CONF_BED_WARMER_OFF = "bed_warmer_off"  # and switched off again
CONF_HEAT_LEAK_OFF = "heat_leak_off"  # minutes a window is open before heating goes off; 0: never
CONF_VOLUME_STEPS = "volume_steps"  # "08:00 35, 23:00 7": satellite volume through the day
CONF_NIGHT_VOLUME = "night_volume"  # percent for the satellites' speakers at night; 0: off
CONF_NIGHT_FROM = "night_volume_from"
CONF_NIGHT_UNTIL = "night_volume_until"
CONF_BEDTIME_SENSOR = "bedtime_sensor"  # optional timestamp sensor: when to be asleep
CONF_BEDTIME = "bedtime_nudges"  # per person: an hour before, bedtime, last call
CONF_SLEEP_GOAL = "sleep_goal_hours"
CONF_MIN_SLEEP = "minimum_sleep_hours"
CONF_BEDTIME_STEPS = "bedtime_steps"  # walk a late habit back, 15 minutes at a time
CONF_NOT_PEOPLE = "not_people"  # person entities that are a tablet or a guest login
CONF_KEEP_CHARGED = "keep_charged"  # battery sensors of devices to charge overnight
CONF_CHARGE_BELOW = "charge_below"  # percent under which they are mentioned
CONF_USUAL_BEDTIME = "usual_bedtime"  # HH:MM, for nights without a morning alarm
CONF_COMFORT = "comfort_offers"  # ask to switch heating or cooling on
CONF_COLD_BELOW = "cold_below"
CONF_WARM_ABOVE = "warm_above"
CONF_SETTLED = "settled_minutes"  # in the room this long: not just passing through
CONF_NOTICES = "facility_notices"
CONF_IDLE = "idle_remarks"
CONF_HOUSEHOLD = "household_remarks"  # about who is home, the seasons, the months
CONF_TALKATIVE = "talkative"  # rare, normal or chatty
CONF_OPENINGS = "open_doors"  # a fridge, an outside door, rain or heat coming in
CONF_BATTERIES = "low_batteries"  # a push, twice at most per battery
CONF_CALLS = "calls"  # quiet and the music paused during a phone call
CONF_LEARN = "learn_habits"  # offer what someone always does, then ask to take it over
CONF_PANEL = "panel"  # her page in the sidebar, for administrators
CONF_TALK_BACK = "talk_back"  # listen for an answer after such a remark
CONF_WELCOME = "welcome_home"  # coming home: what you missed
CONF_MORNING = "morning_greeting"  # wake-up greeting, birthday, how long they slept
CONF_BIRTHDAY_SONG = "birthday_song"  # media id, played before the birthday line
CONF_BIRTHDAY_NAMES = "birthday_names"  # "morgan: Robin, Morgan; alex: Lex"
CONF_MORNING_GLADOS = "glados_mornings"  # matters | always | never
CONF_EVENT_LEAD = "event_heads_up_minutes"  # before a calendar event; 0: only its own
CONF_EVENT_TRAVEL = "event_travel_minutes"  # more for an event elsewhere
CONF_TOMORROW_AT_BEDTIME = "tomorrow_at_bedtime"  # tomorrow's appointments in the bedtime nudge
CONF_LEAVE_HEADS_UP = "leave_heads_up_minutes"  # 0: only "leave now"
CONF_WARM_UP = "warm_up_offer"  # ask on the phone to warm a cold house before someone is back
CONF_RHYTHM = "usual_leave"  # a heads-up before the time someone usually leaves
CONF_REMINDERS = "reminders"  # say due reminders (and keep the night's)
CONF_ALARM_BACKUP = "alarm_backup_minutes"  # a phone alarm not dismissed by then rings the room
CONF_COLD_OUTSIDE = "cold_outside_below"  # degrees: an open window counts as wasteful

DEFAULTS: dict[str, str | int | bool] = {
    CONF_CHAT_AGENT: "",
    CONF_PERSONALITY: True,
    CONF_CHARACTER: "glados",
    CONF_CUSTOM_CHARACTER: "",
    CONF_TEASING: "auto",
    CONF_LANGUAGE: "",
    CONF_CLOCK: "auto",
    CONF_ANNOUNCER: True,
    CONF_HOME_TOWN: "",
    CONF_VOICE_AGENT: "",
    CONF_SEARCH_AGENT: "",
    CONF_BACKUP_AGENTS: [],
    CONF_SWITCH_VOICE: True,
    CONF_BACKUP_PIPELINE: "",
    CONF_CORE_NOTICES: True,
    CONF_HOUSE_NOTES: "",
    CONF_LIVE_HOUSE: True,
    CONF_ROOM_DEVICES: True,
    CONF_OWN_CONTROL: False,
    CONF_ANNOUNCER_VOICE: "",
    CONF_BEEP_IN: "",
    CONF_BEEP_OUT: "",
    CONF_SCHEDULE: "",
    CONF_ROUTINE_MINUTES: 35,
    CONF_CO2_ALERTS: "off",
    CONF_CO2_REMINDER: 30,
    CONF_CO2_REPEATS: 2,
    CONF_SAFETY: True,
    CONF_DUCK: 10,
    CONF_NEAR_ONLY: True,
    CONF_QUIET_WHILE: [],
    CONF_FOCUS_WHILE: [],
    CONF_SETTLE: 90,
    CONF_NEAR_METRES: 0,
    CONF_FIRE_RISK: True,
    CONF_LEFT_ON: True,
    CONF_FIRE_GRACE: 10,
    CONF_AWAY_OFF: 0,
    CONF_AWAY_COMFORT: 0,
    CONF_DEVICE_HEALTH: True,
    CONF_OFFLINE_MINUTES: 60,
    CONF_HEAT_LEAK_OFF: 0,
    CONF_BED_WARM_ABOVE: 21,
    CONF_BED_WARMER_OFF: False,
    CONF_NIGHT_VOLUME: 0,
    CONF_VOLUME_STEPS: "",
    CONF_NIGHT_FROM: "23:00:00",
    CONF_NIGHT_UNTIL: "07:00:00",
    CONF_COLD_OUTSIDE: 8,
    CONF_ALARM_BACKUP: 10,
    CONF_EVENT_LEAD: 15,
    CONF_MORNING_GLADOS: "matters",
    CONF_EVENT_TRAVEL: 30,
    CONF_TOMORROW_AT_BEDTIME: True,
    CONF_REMINDERS: True,
    CONF_BEDTIME_SENSOR: "",
    CONF_LEAVE_HEADS_UP: 15,
    CONF_RHYTHM: True,
    CONF_WARM_UP: True,
    CONF_MORNING: True,
    CONF_WELCOME: True,
    CONF_COMFORT: True,
    CONF_COLD_BELOW: 16,
    CONF_WARM_ABOVE: 25,
    CONF_SETTLED: 10,
    CONF_NOTICES: True,
    CONF_IDLE: True,
    CONF_HOUSEHOLD: True,
    CONF_TALKATIVE: "normal",
    CONF_WEEKLY_REPORT: True,
    CONF_TALK_BACK: False,
    CONF_PANEL: True,
    CONF_OPENINGS: True,
    CONF_BATTERIES: True,
    CONF_LEARN: True,
    CONF_CALLS: True,
    CONF_BEDTIME: True,
    CONF_SLEEP_GOAL: 8,
    CONF_MIN_SLEEP: 6,
    CONF_BEDTIME_STEPS: True,
    CONF_USUAL_BEDTIME: "",
    CONF_KEEP_CHARGED: [],
    CONF_NOT_PEOPLE: [],
    CONF_CHARGE_BELOW: 40,
    CONF_BIRTHDAY_SONG: "",
    CONF_BIRTHDAY_NAMES: "",
}

# Settings from earlier versions, dropped when GLaDOS loads
OBSOLETE_OPTIONS = ("visitors",)

# Labels people put on their own devices
LABEL_GLADOS = "glados"
LABEL_SPEAKER = "glados_speaker"  # the satellite she speaks on in its room
LABEL_RING = "glados_ring"  # a button or script that rings a phone or tag
LABEL_QUIET = "glados_quiet"
LABEL_HEATING = "glados_heating"
LABEL_COOLING = "glados_cooling"
LABEL_OWN_CHIME = "glados_own_chime"
LABEL_BEDROOM = "glados_bedroom"  # on an area: a bedroom, whatever its name
LABEL_APPLIANCE = "glados_appliance"  # a power sensor: say when its cycle is done
LABEL_LEFT_ON = "glados_left_on"  # should not stay on when everyone leaves or sleeps
LABEL_WELCOME = "glados_welcome"  # a light that goes on dim when someone comes home in the dark
LABEL_DOOR = "glados_door"  # a door to outside, whatever its name
LABEL_IGNORE = "glados_ignore"  # she leaves this one alone: no remarks, no learning
LABEL_FIRE_RISK = "glados_fire_risk"  # dangerous when left on too long: a soldering iron

# Device classes that mean someone is in a room
PRESENCE_CLASSES = ("occupancy", "presence", "motion")
BED_CLASSES = ("occupancy", "presence")
BED_PATTERN = r"(^|[._])bed([._]|$)"
BEDROOM_NAME_PATTERN = r"bed|slaap"

# Per-person helpers, found by name: <prefix><person object id>
LEAVE_HELPER_PREFIX = "input_datetime.leave_home_"
ROUTINE_HELPER_PREFIX = "input_number.morning_routine_"
ROUTINE_DEFAULT_HELPER = "input_number.morning_routine_minutes"
# A person's own to-do list: todo.<person object id>_s_list ("Morgan's list")
OWN_LIST_TEMPLATE = "todo.{slug}_s_list"
SHARED_LIST = "todo.to_do"

# Morning alarms count until this hour
MORNING_ENDS_HOUR = 13
