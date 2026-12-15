# Modules and add-ons

GLaDOS works on her own: she needs a chat agent and nothing else. Features that read
another integration (trains, parcels, a vacuum, a doorbell) come in two kinds:

| | Built-in module | Add-on |
|---|---|---|
| Where it lives | `custom_components/glados/modules/`, in this repository | Its own integration and repository |
| How you get it | Comes with GLaDOS; used only when what it reads is in the house | Installed through HACS next to GLaDOS |
| Settings | Under **Configure → Modules** | Its own integration's settings |
| For | Anything most households could use | Anything personal, niche, or someone else's |

Both use the same interface (below), so a module can move out into an add-on, or an
add-on move in as a module, without changing anything else.

## For everyone in the house: on, off, add, remove

- **Switch one off or on:** every module and add-on has a switch on the GLaDOS device
  (Settings → Devices & services → GLaDOS → the device), named **Module <name>** or **Add-on <name>**. The
  same switches are on her page in the sidebar, under **Modules**. Off means she leaves
  out its tools, its instructions, its briefing lines and its background job; nothing
  else changes. The choice survives restarts.
- **Add a module:** nothing to do. Install the integration it reads (a railway or a
  parcel-tracking integration, say) and restart GLaDOS; the module appears by itself,
  and her page lists it as available.
- **Remove a module:** switch it off. Removing the integration it reads also makes it
  go away.
- **Add or remove an add-on:** install or uninstall it in HACS, then add or delete its
  integration under Settings → Devices & services.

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
