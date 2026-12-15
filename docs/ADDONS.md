# Modules and add-ons

GLaDOS works on her own: she needs a chat agent and nothing else. Anything more (trains,
parcels, a letterbox, a 3D printer, your own odd idea) comes as a module. There are three
kinds, all with the same interface:

| | Built-in module | Your own / marketplace module | Add-on |
|---|---|---|---|
| Where it lives | `custom_components/glados/modules/` | `/config/glados_modules/<name>/` | Its own integration |
| How you get it | Comes with GLaDOS | Write it, or install it on her page from a GitHub repository | Through HACS |
| For | What most households could use | Anything at all | A module that needs its own integration (config flow, entities) |

Most people want the middle one: no HACS repository, no pull request to GLaDOS, full
freedom.

## For everyone in the house: on, off, add, remove

- **Switch one off or on:** every module and add-on has a switch on the GLaDOS device
  (Settings → Devices & services → GLaDOS → the device), named **Module <name>** or **Add-on <name>**. The
  same switches are on her page in the sidebar, under **Modules**. Off means she leaves
  out its tools, its instructions, its briefing lines and its background job; nothing
  else changes. The choice survives restarts.
- **Built-in modules:** nothing to do. Install the integration it reads (a railway or a
  parcel-tracking integration, say) and restart GLaDOS; the module appears by itself.
- **From the marketplace:** her page → **Modules** → **Marketplace**. It lists the
  modules in the default list and in any GitHub repository you add there. **Install**
  downloads that version and restarts GLaDOS; **Update** appears when a newer release is
  out (nothing updates by itself); **Remove** deletes it. Only administrators see this.
  A module is code that runs with full access to Home Assistant: install only from
  people you trust, and look at its source first.
- **A broken module** (it fails to load, or throws on start) is left out and shown on
  her page with the reason. She and the other modules carry on.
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
  "what": "Says when there is post.",
  "version": "1.0.0",
  "requirements": []
}
```

`requirements` are Python packages, installed like an integration's.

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

## Writing a built-in module

1. **One file** in `custom_components/glados/modules/`, starting with a docstring that
   says what it does for the person in the house, and what it reads.
2. **Find what it reads by itself:** by integration platform, device class, area and
   label, never a hard-coded entity id. A function such as `parcel_sensors(hass)`.
3. **An `addon(hass)` function** returning an `Addon` (below): its tools, a line of
   instructions, briefing facts, a background job.
4. **Register it** in `modules/__init__.py`: a small `_name()` function returning a
   `Module(key, name, what, available, addon)`, added to `MODULES`, and its key to
   `MODULE_KEYS`. `available(hass)` is
   True only when what it reads is there; `what` is one line for her page.
5. **Settings, if it needs any:** a key in `const.py` (with its default in `DEFAULTS`),
   the field in `config_flow.py` under `SECTIONS["modules"]`, and its label and
   description in `translations/en.json` under `sections.modules`. Prefix the label
   with the module's name ("Parcels: …"). It must work with the defaults.
6. **Tests:** at least one for a house without it (no module, no error) and one for a
   house with it. `tests/test_module_trains.py` and `test_parcels_module` in
   `tests/test_any_household.py` are examples.
7. **Docs:** a row in the README's Modules table, a line in `CHANGELOG.md`.

The smallest complete example is `modules/parcels.py`:

```python
DOMAIN = "parcels"

def parcel_sensors(hass): ...          # what it reads, found by itself

class Parcels(GladosTool):             # a tool: returns facts, she phrases them
    name = "parcels"
    description = "Parcels on their way: 'any parcels?'."
    parameters = p.Schema({})
    async def run(self, hass, args, llm_context):
        return llm.ToolResult(data={...})

def briefing(hass, morning):           # plain sentences for the morning report
    return ["2 parcels are out for delivery today."]

def addon(hass):
    return Addon(domain=DOMAIN, name="Parcels", tools=lambda data: [Parcels(data)],
                 prompt=lambda hass: PROMPT, briefing=briefing)
```

and in `modules/__init__.py`:

```python
def _parcels() -> Module:
    from . import parcels
    return Module("parcels", "Parcels", "What is on its way and what comes today.",
                  lambda hass: bool(parcels.parcel_sensors(hass)), parcels.addon)

MODULES = [_trains, _parcels]
```

## Writing an add-on

An add-on gets three things from GLaDOS, and reuses her instead of copying her:

| It can add | How |
|---|---|
| Tools she can use | `tools`: a function that returns tool objects, usually subclasses of `GladosTool` |
| Lines in her tool instructions | `prompt`: a function that returns a short paragraph |
| A background job | `start`: a function that starts it and returns its stop function. It runs while GLaDOS is loaded |
| Facts for the morning and bedtime briefing | `briefing`: a function `(hass, morning)` that returns plain sentences, such as "Replacement buses run between Hoogkarspel and Hoorn." She picks what matters. Since `API_VERSION = 2` |

And it can use her parts:

| Part | What it does |
|---|---|
| `async_announce(hass, AnnounceRequest(...))` | Speaks in the right room, with her quiet rules, both voices and the beeps |
| `glados_data(hass)` | Her running data: settings (`options`), memory (`memory.get/set/age`) |
| `GladosTool` | A tool base class: arguments validated against `parameters`, then `run(hass, args, llm_context)` |
| `spoken_date`, `days_away`, `resolve_moment`, `parse_time` | Dates worked out in Python, ready to read aloud |
| `clean_for_speech` | Text made safe for the voice |
| `people_home`, `person_area`, `phones` | Who is home, the room they are in, their phones' notify entities |
| `who_is_asking(hass, llm_context, name)` | Who a tool call is for: a name said, else the person in the speaker's room |

Every add-on gets an on/off switch on the GLaDOS device by itself; nothing to do for it. While it is off, GLaDOS leaves out its tools, prompt, briefing and job.

Only what `custom_components.glados.addon` exports is the stable interface (`API_VERSION = 2`). Everything else in GLaDOS can change between versions.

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
- **No hard-coded entities.** Find things through settings, areas and labels.
- **Optional, always.** Missing what it reads means it isn't offered, never an error.
- **Ask, don't act.** Anything that switches something on for people (heating, a light,
  a phone ringing) is offered first, with a button or a yes, never done on a guess.
