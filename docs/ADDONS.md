# Modules and add-ons

GLaDOS works on her own: she needs a chat agent and nothing else. Anything that depends
on what a house happens to have (trains, parcels, a label printer, a letterbox, a 3D
printer, your own odd idea) is a module, installed from the marketplace on her page.
Nothing is built in, so a house carries only what it uses.

| | Module | Add-on |
|---|---|---|
| Where it lives | `/config/glados_modules/<name>/` | Its own integration |
| How you get it | Install it on her page, or write it yourself | Through HACS or the Marketplace |
| For | Anything at all | A module that needs its own integration (config flow, entities) |

Most people want a module: no HACS repository, no pull request to GLaDOS, full freedom.
The first ones are in [glados-modules](https://github.com/vibribbonee/glados-modules).

## For everyone in the house: on, off, add, remove

- **Switch one off or on:** every module and add-on has a switch on the GLaDOS device
  (Settings → Devices & services → GLaDOS → the device), named **Module <name>** or
  **Add-on <name>**. The
  same switches are on her page in the sidebar, under **Modules**. Off means she leaves
  out its tools, its instructions, its briefing lines and its background job; nothing
  else changes. The choice survives restarts.
- **From the marketplace:** her page → **Cores** (modules are called cores on her page). It lists the
  modules in the default list and in any GitHub repository you add there. Each shows
  what it needs (with a button to add an integration it needs from the Marketplace)
  and, behind **Setup**, how to set it up. **Install**
  downloads that version and restarts GLaDOS; **Update** appears when a newer release is
  out (nothing updates by itself); **Remove** deletes it. Only administrators see this.
  A module is code that runs with full access to Home Assistant: install only from
  people you trust, and look at its source first.
- **A broken module** (it fails to load, or throws on start) is left out and shown on
  her page with the reason. She and the other modules carry on.
- **Its settings,** when it has any, open with **Settings** on its card on her page.
- **Add or remove an add-on:** install or uninstall it in HACS, then add or delete its
  integration under Settings → Devices & services.

## Writing your own module

A folder in `/config/glados_modules/`, named like `letterbox` (a-z, 0-9, _):

```
/config/glados_modules/letterbox/
    glados_module.json
    __init__.py
```

`glados_module.json`:

```json
{
  "name": "Letterbox",
  "icon": "mdi:mailbox-outline",
  "what": "Says when there is post.",
  "version": "1.0.0",
  "glados": "0.39.0",
  "requirements": [],
  "needs": [
    "A sensor on the letterbox flap",
    {"name": "Some integration", "url": "https://github.com/you/some-integration",
     "repository": "you/some-integration"}
  ],
  "setup": "1. Put a contact sensor on the letterbox.\n2. Install this module.",
  "settings": [
    {"name": "quiet_minutes", "required": true, "default": 60,
     "selector": {"number": {"min": 0, "max": 240, "unit_of_measurement": "min"}},
     "label": "Quiet after post", "help": "A flap that bangs twice is one delivery."}
  ]
}
```

- `icon`: any [Material Design icon](https://pictogrammers.com/library/mdi/), `mdi:…`.
- `image`: your own icon instead, a file in the module's folder (`icon.svg` or a `.png`,
  at most 30 kB). Shown as a picture, square, about 30 pixels.
- `glados`: the oldest GLaDOS version it works with. On an older GLaDOS her page shows
  "Needs GLaDOS 0.50.0" instead of Install, and Update all skips it.
- `retired`: stop offering a module: `"retired": "Use Buses instead."` (or `true`), with
  `"replaced_by": "buses"` for the one that takes over. It leaves Available; houses that
  have it see it under Retired with your reason and a link to the replacement. It keeps
  working there. To retire a whole repository, archive it on GitHub (Settings → Archive
  this repository): every module in it shows as retired.
- `requirements`: Python packages, installed like an integration's.
- `needs`: what the house needs, shown on its card. Plain words, or a name with a `url`
  and a `repository` (`owner/name`) for an **Add from Marketplace** button.
- `uses`: the integrations it works with, `{"domain": "hvcgroep", "name": "HVC Groep"}`.
  Her page marks the ones a house has ("In your house: ✓ HVC Groep"), on the module and
  in the Marketplace, so people see what suits them.
- `setup`: the steps, shown behind **Setup**. Plain text; `\n` for a new line.
- `settings`: in Home Assistant's form format (any
  [selector](https://www.home-assistant.io/docs/blueprint/selectors/): entity, area,
  number, time, text, media, …), plus `label`, `help` and `default`. Her page shows them
  with Home Assistant's own pickers; the module reads them with
  `module_settings(hass, "letterbox")` from `custom_components.glados.addon`. Saving
  them restarts GLaDOS, so a module can read them once when it starts.
  Tip: when a module finds things by itself, give it an entity picker too ("empty: found
  by themselves"), for the house where names don't match.

`__init__.py`:

```python
from homeassistant.helpers import llm
import probatio as p
from custom_components.glados.addon import Addon, GladosTool


def letterbox(hass):
    """Found by itself: a door or opening sensor with 'letterbox' or 'mail' in its name."""
    return [s for s in hass.states.async_all("binary_sensor")
            if any(w in (s.name or "").lower() for w in ("letterbox", "mail"))]


class Post(GladosTool):
    name = "post"
    description = "Whether post came today: 'any post?'."
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        return llm.ToolResult(data={"opened_today": [s.name for s in letterbox(hass) if s.state == "on"]})


def available(hass):          # optional: offered only when this is True
    return bool(letterbox(hass))


def addon(hass):
    return Addon(domain="letterbox", name="Letterbox", tools=lambda data: [Post(data)],
                 prompt=lambda hass: "For post, use the post tool.")
```

Restart GLaDOS (reload her under Devices & services) and it's there, with a switch.
Everything an `Addon` can hold (tools, instructions, briefing lines, a background job,
words to speak through her) is under "Writing an add-on" below.

### Sharing it: publishing to the marketplace

1. Put it in a public GitHub repository, in a `glados_modules/` folder. One repository
   can hold any number of modules:
   ```
   your-repo/
       glados_modules/
           letterbox/
               glados_module.json
               __init__.py
           printer3d/
               ...
   ```
2. Make a GitHub release (a tag like `v1.0.0`). Her page offers the newest release;
   without releases it offers the newest commit. Bump `version` in
   `glados_module.json` with each release.
3. Anyone can now add your repository on her page by its name (`you/your-repo`).
4. To be in everyone's list: a pull request adding your repository to `modules.json`
   in this repository. Look at the code you're asking people to run: it is read before
   it is listed.

## Writing an add-on

An add-on gets three things from GLaDOS, and reuses her instead of copying her:

| It can add | How |
|---|---|
| Tools she can use | `tools`: a function that returns tool objects, usually subclasses of `GladosTool` |
| Lines in her tool instructions | `prompt`: a function that returns a short paragraph |
| A background job | `start`: a function that starts it and returns its stop function. It runs while GLaDOS is loaded |
| Facts for the morning and bedtime briefing | `briefing`: a function `(hass, morning)` that returns plain sentences, such as "Replacement buses run between Hoogkarspel and Hoorn." She picks what matters. Since `API_VERSION = 2` |
| Quiet rooms | `quiet`: a function `(hass)` that returns `{area id or "*": reason}`. She says nothing unprompted there while it is in the result (a focus timer, a meeting). Since `API_VERSION = 3` |
| Profiles | `profile`: a function `(hass, person entity id)` that returns profile fields: `preferred_name`, `nicknames`, `pronoun_subject` / `_object` / `_possessive` / `_reflexive`, `birthday`, `bedtime`, `wake_time`, `bedroom`, `notify_entity`, `preferred_temperature`, `lives_here`. They fill in what the person entity's own attributes leave out, so profiles can live anywhere: a calendar, a file, another integration. Since `API_VERSION = 4` |

And it can use her parts:

| Part | What it does |
|---|---|
| `async_announce(hass, AnnounceRequest(...))` | Speaks in the right room, with her quiet rules, both voices and the beeps |
| `glados_data(hass)` | Her running data: settings (`options`), memory (`memory.get/set/age`) |
| `GladosTool` | A tool base class: arguments validated against `parameters`, then `run(hass, args, llm_context)` |
| `spoken_date`, `days_away`, `resolve_moment`, `parse_time` | Dates worked out in Python, ready to read aloud |
| `clean_for_speech` | Text made safe for the voice |
| `people_home`, `person_area`, `phones` | Who is home, the room they are in, their phones' notify entities |
| `household_people` | Who gets pushes about the house, by their **Household notices** setting. Not for danger or a person's own things |
| `who_is_asking(hass, llm_context, name)` | Who a tool call is for: a name said, else the person in the speaker's room |

Every add-on gets an on/off switch on the GLaDOS device by itself; nothing to do for it. While it is off, GLaDOS leaves out its tools, prompt, briefing and job.

Only what `custom_components.glados.addon` exports is the stable interface (`API_VERSION = 3`). Everything else in GLaDOS can change between versions.

## A minimal add-on

`custom_components/glados_trains/manifest.json`:

```json
{
  "domain": "glados_trains",
  "name": "GLaDOS trains",
  "config_flow": true,
  "dependencies": ["glados"],
  "version": "0.1.0"
}
```

`custom_components/glados_trains/__init__.py`:

```python
from homeassistant.helpers import llm
import probatio as p

from custom_components.glados.addon import Addon, GladosTool, async_register_addon


class NextTrain(GladosTool):
    name = "next_train"
    description = "When the next train leaves, and when to leave home for it."
    parameters = p.Schema({})

    async def run(self, hass, args, llm_context):
        return llm.ToolResult(data={"departs": "08:12", "leave_home": "07:57"})


async def async_setup_entry(hass, entry):
    entry.async_on_unload(
        async_register_addon(
            hass,
            Addon(
                domain="glados_trains",
                name="Trains",
                tools=lambda data: [NextTrain(data)],
                prompt=lambda hass: "For anything about trains, use the train tools.",
            ),
        )
    )
    return True


async def async_unload_entry(hass, entry):
    return True
```

The add-on's tools appear in her own LLM API (the **GLaDOS** option under the chat agent's **Control Home Assistant**), marked with the add-on's domain. Removing the add-on removes them.

## Rules that keep her herself

- **Return facts, not prose.** Tools return the data spelled out ("08:12", "in 3 days"); she phrases it. Never make the model calculate a date.
- **Set pieces for what must land.** A warning or a "leave now" uses fixed lines, not improvised ones. Write your own lines: nothing from the games (see docs/VOICE.md).
- **Speak through `async_announce`.** Then the quiet rules (sleep, Do Not Disturb, a video) and the speaking schedule hold for the add-on too.
- **Say how much it matters.** `chatter=True` for a remark nobody asked for: it waits while
  something in "Fewer remarks while" is on, or someone sleeps elsewhere. `important=True`
  for what matters now (a visitor at the door, a warning, a train to catch): it comes
  through a film, the schedule, "Only what's important while" and modules' quiet. Sleep,
  calls and Do Not Disturb still hold. Use it sparingly: important for everything is
  important for nothing. Only `wake=True` (alarms, safety) rings past everything. Needs
  GLaDOS 0.42.0.
- **No hard-coded entities.** Find things through settings, areas and labels.
- **Optional, always.** Missing what it reads means it isn't offered, never an error.
- **Ask, don't act.** Anything that switches something on for people (heating, a light,
  a phone ringing) is offered first, with a button or a yes, never done on a guess.
