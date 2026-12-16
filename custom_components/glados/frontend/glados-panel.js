// Her page in the Home Assistant sidebar. One web component, no build step.
// The look: a test facility's notice board. White, thin grey rules, numbered
// chambers, one orange and one blue accent. Our own drawing and words.

const ORANGE = "#f28c28";
const BLUE = "#2f8fd8";

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Home Assistant's own form (searchable entity pickers, the media browser, areas,
// languages, times) is loaded by its config pages. A custom page asks for it the same
// way; when it can't, the plain fields below are used instead.
function loadHaForm() {
  if (customElements.get("ha-form") && customElements.get("ha-selector")) return Promise.resolve(true);
  const late = new Promise((done) => setTimeout(() => done(false), 6000));
  return Promise.race([fetchHaForm(), late]);
}

async function fetchHaForm() {
  try {
    await customElements.whenDefined("partial-panel-resolver");
    const resolver = document.createElement("partial-panel-resolver");
    resolver.hass = { panels: [{ url_path: "tmp", component_name: "config" }] };
    resolver._updateRoutes();
    await resolver.routerOptions.routes.tmp.load();
    await customElements.whenDefined("ha-panel-config");
    const config = document.createElement("ha-panel-config");
    await config.routerOptions.routes.automation.load();
    await customElements.whenDefined("ha-form");
    return true;
  } catch (err) {
    return false;
  }
}

const REASONS = {
  "quiet mode": "quiet mode was on",
  "": "",
};

class GladosPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._error = "";
    this._tab = "activity";
    this._settings = null;
    this._market = null;
    this._notice = "";
    this._busy = false;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }

  set narrow(value) {
    this._narrow = value;
  }

  connectedCallback() {
    // Only the live tabs refresh by themselves: a form being filled in is never wiped.
    this._timer = setInterval(() => {
      if (!["settings", "modules"].includes(this._tab)) this._load();
    }, 30000);
    this._render();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  async _load() {
    if (!this._hass) return;
    try {
      this._data = await this._hass.callWS({ type: "glados/overview" });
      this._error = "";
    } catch (err) {
      this._error = err.message || String(err);
    }
    this._render();
  }

  async _call(message, notice) {
    this._busy = true;
    this._notice = "Working.";
    this._render();
    try {
      const result = await this._hass.callWS(message);
      this._notice = notice || "";
      return result;
    } catch (err) {
      this._notice = `Not done: ${err.message || err}`;
      return null;
    } finally {
      this._busy = false;
    }
  }

  async _loadSettings() {
    const [settings, haForm] = await Promise.all([this._call({ type: "glados/settings" }, ""), loadHaForm()]);
    this._settings = settings;
    this._haForm = haForm;
    this._formData = {};
    for (const sec of settings?.sections || []) this._formData[sec.name] = { ...sec.data };
    this._render();
  }

  _mountForms() {
    if (!this._haForm || !this._settings) return;
    const choices = this._settings.choices || {};
    for (const slot of this.shadowRoot.querySelectorAll("[data-haform]")) {
      const sec = this._settings.sections.find((s) => s.name === slot.dataset.haform);
      const labels = Object.fromEntries(sec.fields.map((f) => [f.key, f]));
      const form = document.createElement("ha-form");
      form.hass = this._hass;
      form.schema = sec.schema;
      form.data = this._formData[sec.name];
      form.computeLabel = (item) => labels[item.name]?.label || item.name;
      form.computeHelper = (item) => labels[item.name]?.help || "";
      form.localizeValue = (key) => {
        const [selector, , value] = key.split(".");
        return choices[selector]?.options?.[value] || value;
      };
      form.addEventListener("value-changed", (ev) => {
        this._formData[sec.name] = ev.detail.value;
        form.data = ev.detail.value;
      });
      slot.replaceWith(form);
    }
  }

  async _loadMarket(refresh = false) {
    const found = await this._call({ type: "glados/market", refresh }, "");
    if (found) this._market = found;
    this._render();
  }

  async _saveSection(form) {
    const name = form.dataset.section;
    const section = this._settings.sections.find((s) => s.name === name);
    let values = {};
    if (this._haForm) values = { ...this._formData[name] };
    else
    for (const field of section.fields) {
      if (this._haForm) break;
      const el = form.querySelector(`[name="${CSS.escape(field.key)}"]`);
      const many = form.querySelectorAll(`[data-many="${CSS.escape(field.key)}"]:checked`);
      if (field.kind === "boolean") values[field.key] = !!(el && el.checked);
      else if (field.kind === "number") values[field.key] = el && el.value !== "" ? Number(el.value) : null;
      else if (field.kind === "select" && field.config.multiple) values[field.key] = [...many].map((m) => m.value);
      else if (field.kind === "entity" && field.config.multiple)
        values[field.key] = (el?.value || "").split(/[\s,]+/).filter(Boolean);
      else if (field.kind === "time") values[field.key] = el?.value ? (el.value.length === 5 ? el.value + ":00" : el.value) : "";
      else values[field.key] = el ? el.value.trim() : "";
    }
    const saved = await this._call({ type: "glados/settings_save", section: name, values },
      "Saved. She restarts for a moment to use it.");
    this._render();
    if (saved) setTimeout(() => this._loadSettings(), 4000);

  }

  async _market_do(action, el) {
    const { repo, key, ref } = el.dataset;
    if (action === "install" || action === "update") {
      const ok = confirm(
        `${key} from ${repo} is code that runs with full access to your Home Assistant.\n\n` +
          "Only install modules from people you trust. Install it?"
      );
      if (!ok) return;
      await this._call({ type: "glados/market_install", repo, key, ref }, `${key} installed. She restarts to load it.`);
    } else if (action === "update_all") {
      const names = (this._market?.offers || []).filter((o) => o.installed && o.installed !== o.ref && !o.local)
        .map((o) => `${o.name || o.key} → ${o.version}`);
      if (!names.length || !confirm(`Update ${names.length} module${names.length > 1 ? "s" : ""}?\n\n${names.join("\n")}\n\n` +
        "Module updates are code from their authors, with full access to your Home Assistant.")) return;
      const done = await this._call({ type: "glados/market_update_all" }, "");
      if (done) {
        const failed = Object.entries(done.failed || {}).map(([k, why]) => `${k}: ${why}`);
        this._notice = `${done.updated.length} updated. She restarts to load them.` +
          (failed.length ? ` Not updated: ${failed.join("; ")}` : "");
        this._render();
      }
    } else if (action === "remove") {
      if (!confirm(`Remove ${key}? Its folder is deleted.`)) return;
      await this._call({ type: "glados/market_remove", key }, `${key} removed. She restarts.`);
      this._moduleView = null;
    } else if (action === "drop") {
      await this._call({ type: "glados/market_source", repo, add: false }, "");
    }
    setTimeout(() => {
      this._load();
      this._loadMarket();
    }, 4000);
    this._render();
  }

  async _addSource(input) {
    const repo = input.value.trim();
    if (!repo) return;
    const found = await this._call({ type: "glados/market_source", repo, add: true }, "Repository added.");
    if (found) this._market = found;
    this._render();
  }

  _field(f) {
    const id = esc(f.key);
    const c = f.config || {};
    const label = `<label for="f-${id}">${esc(f.label)}${f.required ? "" : ' <span class="opt">optional</span>'}</label>`;
    const help = f.help ? `<p class="help">${esc(f.help)}</p>` : "";
    let input;
    if (f.kind === "boolean") {
      return `<div class="field check"><label><input type="checkbox" id="f-${id}" name="${id}" ${f.value ? "checked" : ""}> ${esc(f.label)}</label>${help}</div>`;
    } else if (f.kind === "number") {
      input = `<input type="number" id="f-${id}" name="${id}" value="${esc(f.value ?? "")}" ${c.min != null ? `min="${c.min}"` : ""} ${c.max != null ? `max="${c.max}"` : ""} step="${c.step ?? "any"}"> <span class="unit">${esc(c.unit_of_measurement || "")}</span>`;
    } else if (f.kind === "select") {
      const options = (c.options || []).map((o) => (typeof o === "string" ? { value: o, label: o } : o));
      if (c.multiple) {
        const chosen = new Set(f.value || []);
        input = options.map((o) => `<label class="many"><input type="checkbox" data-many="${id}" value="${esc(o.value)}" ${chosen.has(o.value) ? "checked" : ""}> ${esc(o.label)}</label>`).join("");
      } else if (c.custom_value) {
        input = `<input id="f-${id}" name="${id}" list="l-${id}" value="${esc(f.value ?? "")}"><datalist id="l-${id}">${options.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</datalist>`;
      } else {
        input = `<select id="f-${id}" name="${id}">${f.required ? "" : '<option value=""></option>'}${options.map((o) => `<option value="${esc(o.value)}" ${o.value === f.value ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>`;
      }
    } else if (f.kind === "entity") {
      const domains = [].concat(c.domain || (c.filter && c.filter[0]?.domain) || []);
      const cls = [].concat(c.device_class || (c.filter && c.filter[0]?.device_class) || []);
      const ids = Object.values(this._hass.states)
        .filter((st) => (!domains.length || domains.includes(st.entity_id.split(".")[0])) && (!cls.length || cls.includes(st.attributes.device_class)))
        .map((st) => st.entity_id).sort();
      const value = Array.isArray(f.value) ? f.value.join(", ") : f.value ?? "";
      input = `<input id="f-${id}" name="${id}" list="l-${id}" value="${esc(value)}" placeholder="${c.multiple ? "entity ids, separated by commas" : "an entity id"}"><datalist id="l-${id}">${ids.map((e) => `<option value="${esc(e)}">`).join("")}</datalist>`;
    } else if (f.kind === "time") {
      input = `<input type="time" id="f-${id}" name="${id}" value="${esc((f.value || "").slice(0, 5))}">`;
    } else if (f.kind === "text" && c.multiline) {
      input = `<textarea id="f-${id}" name="${id}" rows="5">${esc(f.value ?? "")}</textarea>`;
    } else {
      input = `<input id="f-${id}" name="${id}" value="${esc(Array.isArray(f.value) ? f.value.join(", ") : f.value ?? "")}">`;
    }
    return `<div class="field">${label}<div class="input">${input}</div>${help}</div>`;
  }

  _settingsTab() {
    const s = this._settings;
    if (!s) return `<p class="empty">Loading her settings.</p>`;
    if (!s.loaded) return `<p class="empty">GLaDOS is not loaded.</p>`;
    return s.sections
      .map((sec, i) => `<details data-open="${esc(sec.name)}" ${(this._open ? this._open.has(sec.name) : i === 0) ? "open" : ""}><summary><span class="num">${String(i + 1).padStart(2, "0")}</span>${esc(sec.title)}</summary>
        ${sec.help ? `<p class="help section">${esc(sec.help)}</p>` : ""}
        <form data-section="${esc(sec.name)}">${this._haForm ? `<div data-haform="${esc(sec.name)}"></div>` : sec.fields.map((f) => this._field(f)).join("")}
        <div class="save"><button type="submit" ${this._busy ? "disabled" : ""}>Save ${esc(sec.title)}</button></div></form></details>`)
      .join("");
  }

  _marketplace() {
    const m = this._market;
    const top = `<div class="market-head"><h3>Marketplace</h3>
      <p class="warning">Modules from the marketplace are code written by other people. They run with full access to your Home Assistant. Install only from people you trust; you can see each one's source on GitHub first.</p>
      <form class="add"><input name="repo" placeholder="Add a GitHub repository: owner/name"><button type="submit">Add</button>
      <button type="button" class="plain" data-refresh>Check again</button></form></div>`;
    if (!m) return top + `<p class="empty">Looking for modules.</p>`;

    const rows = m.offers.length
      ? m.offers
          .map((o) => {
            const data = `data-repo="${esc(o.repo)}" data-key="${esc(o.key)}" data-ref="${esc(o.ref)}"`;
            const update = o.installed && o.installed !== o.ref;
            const buttons = o.local
              ? `<span class="small">a module with this name is already in your folder</span>`
              : o.installed
              ? `${update ? `<button data-market="update" ${data}>Update to ${esc(o.version)}</button>` : `<span class="small">installed</span>`}
                 <button class="plain" data-market="remove" ${data}>Remove</button>`
              : `<button data-market="install" ${data}>Install</button>`;
            return `<div class="offer">${this._icon(o.icon || "mdi:puzzle-outline", o.name, o.image)}<div class="what"><strong>${esc(o.name)}</strong> <span class="small">${esc(o.version)}</span>
              <div class="small">${esc(o.what)}</div>${this._about(o)}
              <div class="small">from <a href="https://github.com/${esc(o.repo)}" target="_blank" rel="noreferrer">${esc(o.repo)}</a></div></div>
              <div class="actions">${buttons}</div></div>`;
          })
          .join("")
      : `<p class="empty">No modules found yet. Add a repository above, or propose yours for the default list.</p>`;
    const problems = Object.entries(m.problems || {})
      .map(([where, why]) => `<li>${esc(where)}: ${esc(why)}</li>`)
      .join("");
    const sources = (m.sources || [])
      .map((r) => `<li>${esc(r)} <button class="plain" data-market="drop" data-repo="${esc(r)}">Forget</button></li>`)
      .join("");
    return top + `<div class="market">${rows}</div>
      ${sources ? `<p class="small pad">Repositories you added:</p><ul class="sources">${sources}</ul>` : ""}
      ${problems ? `<ul class="problems">${problems}</ul>` : ""}`;
  }

  async _module(domain, on) {
    await this._hass.callWS({ type: "glados/module", domain, on });
    this._load();
  }

  async _habit(entity_id, action) {
    await this._hass.callWS({ type: "glados/habit", entity_id, action });
    this._load();
  }

  _chamber(number, title, body) {
    return `<section class="chamber">
      <header><span class="number">${String(number).padStart(2, "0")}</span><h2>${esc(title)}</h2></header>
      ${body}
    </section>`;
  }

  _activity(d) {
    if (!d.history.length) return `<p class="empty">Nothing said yet since the last restart.</p>`;
    const rows = d.history
      .map((h) => {
        const said = h.spoken ? (h.speech || h.what) : h.what;
        const after = h.spoken && h.after ? `<div class="after">${esc(h.after)}</div>` : "";
        const status = h.spoken
          ? `<span class="tag spoke">said${h.area ? " · " + esc(h.area) : ""}</span>`
          : `<span class="tag held">held · ${esc(REASONS[h.reason] ?? h.reason)}</span>`;
        return `<li class="${h.spoken ? "" : "quiet"}">
          <span class="time">${esc(h.time)}</span>
          <span class="voice ${h.voice === "announcer" ? "announcer" : "her"}">${h.voice === "announcer" ? "Announcer" : "Her"}</span>
          <div class="line">${esc(said)}${after}</div>${status}</li>`;
      })
      .join("");
    return `<ul class="log">${rows}</ul>`;
  }

  _rooms(d) {
    if (!d.rooms.length) return `<p class="empty">No rooms with a speaker or a sensor yet.</p>`;
    return `<div class="grid">${d.rooms
      .map((r) => {
        const state = r.sleeping ? "asleep" : r.in_bed ? "in bed" : r.occupied ? "occupied" : "empty";
        const notes = [
          r.temperature && `${esc(r.temperature)}`,
          r.co2 != null && `CO₂ ${r.co2} ppm`,
          r.open_windows.length && `open: ${esc(r.open_windows.join(", "))}`,
          r.watching.length && `watching: ${esc(r.watching.join(", "))}`,
          r.quiet.length && `quiet: ${esc(r.quiet.join(", "))}`,
        ].filter(Boolean);
        return `<div class="card">
          <div class="card-head"><h3>${esc(r.name)}</h3><span class="state ${state.replace(" ", "-")}">${state}</span></div>
          ${r.people.length ? `<p>${esc(r.people.join(", "))}</p>` : ""}
          <p class="small">${notes.join(" · ") || "&nbsp;"}</p>
          <p class="small">${r.satellite ? (r.may_speak ? "She may speak here now." : "She keeps quiet here now.") : "No speaker."}</p>
        </div>`;
      })
      .join("")}</div>`;
  }

  _people(d) {
    if (!d.people.length) return `<p class="empty">No residents found. A person with a phone or a login counts.</p>`;
    return `<table class="people"><thead><tr><th>Resident</th><th>Where</th><th>Usually leaves</th><th>Usually back</th><th>Sleep, last week</th></tr></thead><tbody>${d.people
      .map(
        (p) => `<tr><td>${esc(p.name)}</td><td><span class="dot ${p.home ? "home" : "away"}"></span>${esc(p.where)}</td>
        <td>${esc(p.usual_leave) || "—"}</td><td>${esc(p.usual_back) || "—"}</td><td>${esc(p.sleep) || "—"}</td></tr>`
      )
      .join("")}</tbody></table>`;
  }

  _habits(d) {
    if (!d.habits.length)
      return `<p class="empty">No habits yet. Switch the same thing on most days, and she will notice.</p>`;
    const when = (h) =>
      h.kind === "after_charger" ? "off after the phone goes on its charger" : h.kind === "entry" ? "on entering the room" : "at about the same time";
    return `<table><thead><tr><th>Device</th><th>When</th><th>Status</th><th></th></tr></thead><tbody>${d.habits
      .map((h) => {
        const status = h.auto ? "she does it" : h.declined ? "you said no" : h.resting ? "resting" : "she asks";
        const id = esc(h.entity_id);
        return `<tr><td>${esc(h.name)}</td><td>${when(h)}</td><td>${status}</td><td class="actions">
          ${h.auto ? `<button data-habit="${id}" data-action="stop">Stop</button>` : `<button data-habit="${id}" data-action="auto">Let her</button>`}
          <button class="plain" data-habit="${id}" data-action="forget">Forget</button></td></tr>`;
      })
      .join("")}</tbody></table>`;
  }

  _icon(icon, name, image) {
    // A module's own picture, as an image: an SVG in an <img> can't run anything.
    if (image && /^(data:image\/(svg\+xml|png);base64,|https:\/\/raw\.githubusercontent\.com\/)/.test(image))
      return `<img class="icon picture" src="${esc(image)}" alt="">`;
    if (icon && customElements.get("ha-icon")) return `<ha-icon class="icon" icon="${esc(icon)}"></ha-icon>`;
    return `<span class="icon letter">${esc((name || "?").slice(0, 1).toUpperCase())}</span>`;
  }

  _about(item) {
    const need = (n) => {
      if (typeof n === "string") n = { name: n };
      const name = n.url ? `<a href="${esc(n.url)}" target="_blank" rel="noreferrer">${esc(n.name)}</a>` : esc(n.name);
      const [owner, repository] = (n.repository || "").split("/");
      const hacs = n.repository
        ? ` <a class="hacs" href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=${encodeURIComponent(owner)}&repository=${encodeURIComponent(repository)}&category=integration" target="_blank" rel="noreferrer">Add from Marketplace</a>`
        : "";
      return `<li>${name}${hacs}</li>`;
    };
    const needs = (item.needs || []).length
      ? `<div class="small needs">Needs:<ul>${item.needs.map(need).join("")}</ul></div>` : "";
    const found = (item.found || []).length
      ? `<div class="small found">In your house: ${item.found.map((n) => `<span class="chip">✓ ${esc(n)}</span>`).join(" ")}</div>` : "";
    const works = (item.uses || []).length && !(item.found || []).length
      ? `<div class="small works">Works with ${item.uses.slice(0, 8).map((u) => esc(u.name)).join(", ")}${item.uses.length > 8 ? ", …" : ""}</div>` : "";
    const setup = item.setup
      ? `<details class="setup"><summary>Setup</summary><div class="steps">${esc(item.setup)}</div></details>` : "";
    return found + works + needs + setup;
  }

  async _openModule(key) {
    // Each module has its own screen: what it does, what it needs, setup, its settings.
    this._moduleView = key;
    this._notice = "";
    this._modSettings = this._modSettings || {};
    this._render();
    const m = (this._data?.modules || []).find((x) => x.domain === key);
    const work = [loadHaForm(), m?.settings ? this._hass.callWS({ type: "glados/module_settings", key }) : null];
    if (!this._market) work.push(this._hass.callWS({ type: "glados/market", refresh: false }).catch(() => null));
    const [haForm, found, market] = await Promise.all(work);
    this._haForm = haForm;
    if (found) this._modSettings[key] = found;
    if (market) this._market = market;
    this._render();
  }

  _closeModule() {
    this._moduleView = null;
    this._notice = "";
    this._render();
  }

  _moduleScreen(m) {
    const offer = (this._market?.offers || []).find((o) => o.key === m.domain && o.installed);
    const data = offer ? `data-repo="${esc(offer.repo)}" data-key="${esc(offer.key)}" data-ref="${esc(offer.ref)}"` : "";
    const update = offer && offer.installed !== offer.ref
      ? `<button data-market="update" ${data}>Update to ${esc(offer.version)}</button>` : "";
    const remove = m.kind === "installed"
      ? `<button class="plain" data-market="remove" data-key="${esc(m.domain)}" data-repo="" data-ref="">Remove</button>` : "";
    const source = offer
      ? `from <a href="https://github.com/${esc(offer.repo)}" target="_blank" rel="noreferrer">${esc(offer.repo)}</a>`
      : m.kind === "installed" ? "in /config/glados_modules" : "an add-on integration";
    const status = m.broken
      ? `<p class="broken">Broken: ${esc(m.broken)}</p>`
      : m.available
        ? `<label class="switch"><input type="checkbox" data-module="${esc(m.domain)}" ${m.on ? "checked" : ""}><span>${m.on ? "On" : "Off"}</span></label>`
        : `<p class="small">Not active yet: what it needs isn't in the house. See below.</p>`;
    const needs = (m.needs || []).length || m.setup || (m.uses || []).length
      ? `<section class="msection"><h3>What it needs</h3>${this._about({ ...m, setup: "" })}
         ${m.setup ? `<h3>Setup</h3><div class="steps">${esc(m.setup)}</div>` : ""}</section>` : "";
    const settings = m.settings
      ? `<section class="msection"><h3>Settings</h3>${this._modSettings?.[m.domain]
          ? this._moduleForm(m.domain) : `<p class="small">Loading.</p>`}</section>`
      : `<section class="msection"><h3>Settings</h3><p class="small">This module has no settings.</p></section>`;
    return `<div class="mscreen">
      <button class="plain back" data-back>← All modules</button>
      <header class="mhead">${this._icon(m.icon || "mdi:puzzle-outline", m.name, m.image)}
        <div><h2>${esc(m.name)}</h2><p class="small">${m.version ? `version ${esc(m.version)} · ` : ""}${source}</p></div></header>
      <p>${esc(m.what || "")}</p>
      <div class="row">${status}${update}${remove}</div>
      ${needs}${settings}</div>`;
  }

  async _saveModuleSettings(key) {
    const form = this._modSettings[key];
    let values = { ...form.data };
    if (!this._haForm) {
      const box = this.shadowRoot.querySelector(`[data-modform="${CSS.escape(key)}"]`);
      for (const item of form.schema) {
        const el = box.querySelector(`[name="${CSS.escape(item.name)}"]`);
        const kind = Object.keys(item.selector || { text: {} })[0];
        if (!el) continue;
        if (kind === "boolean") values[item.name] = el.checked;
        else if (kind === "number") values[item.name] = el.value === "" ? null : Number(el.value);
        else if (kind === "entity" && item.selector.entity?.multiple)
          values[item.name] = el.value.split(/[\s,]+/).filter(Boolean);
        else values[item.name] = el.value.trim();
      }
    }
    if (key.startsWith("recipe:")) {
      const id = key.slice(7);
      const result = await this._call({ type: "glados/recipes", save: { ...values, id: id === "new" ? undefined : id, on: form.on ?? true } },
        "Recipe saved.");
      if (result) {
        this._recipes = result;
        delete this._modSettings[key];
      }
      this._render();
      return;
    }
    const saved = await this._call({ type: "glados/module_settings", key, values },
      "Saved. She restarts for a moment to use it.");
    if (saved) this._modSettings[key] = saved;
    this._render();
  }

  async _loadRecipes() {
    const [found, haForm] = await Promise.all([this._hass.callWS({ type: "glados/recipes" }).catch((e) => ({ error: e.message })), loadHaForm()]);
    this._haForm = haForm;
    this._recipes = found;
    this._render();
  }

  _editRecipe(id) {
    const r = this._recipes;
    const recipe = id === "new" ? { ...r.defaults } : r.recipes.find((x) => x.id === id);
    this._modSettings = this._modSettings || {};
    this._modSettings[`recipe:${id}`] = { schema: r.schema, data: { ...recipe }, labels: r.labels, helps: r.helps, on: recipe.on };
    this._render();
  }

  async _recipeAction(action, id) {
    if (action === "delete") {
      if (!confirm("Delete this recipe?")) return;
      this._recipes = (await this._call({ type: "glados/recipes", delete: id }, "Deleted.")) || this._recipes;
    } else if (action === "toggle") {
      const recipe = this._recipes.recipes.find((x) => x.id === id);
      this._recipes = (await this._call({ type: "glados/recipes", save: { ...recipe, on: !recipe.on } }, recipe.on ? "Off." : "On.")) || this._recipes;
    } else if (action === "run") {
      const result = await this._call({ type: "glados/recipes", run: id }, "");
      if (result) {
        const ran = result.ran || {};
        this._notice = !ran.ran ? `Not now: ${ran.why || "its conditions don't hold"}.` : ran.spoken ? "Done, and said." : "Done.";
        this._recipes = result;
      }
    } else if (action === "share") {
      const recipe = this._recipes.recipes.find((x) => x.id === id);
      try { await navigator.clipboard.writeText(recipe.shared); this._notice = "Copied. Paste it on someone else's GLaDOS page."; }
      catch (e) { prompt("Copy this recipe:", recipe.shared); }
    } else if (action === "paste") {
      const text = prompt("Paste a recipe:");
      if (!text) return;
      this._recipes = (await this._call({ type: "glados/recipes", paste: text }, "Recipe added.")) || this._recipes;
    } else if (action === "cancel") {
      delete this._modSettings[`recipe:${id}`];
    }
    this._render();
  }

  _recipesTab() {
    const r = this._recipes;
    if (!r) return `<p class="empty">Loading recipes.</p>`;
    if (r.error) return `<p class="error">${esc(r.error)}</p>`;
    const editing = Object.keys(this._modSettings || {}).find((k) => k.startsWith("recipe:"));
    if (editing) {
      const id = editing.slice(7);
      return `<div class="mscreen"><button class="plain back" data-recipe="cancel" data-id="${esc(id)}">← All recipes</button>
        <h2 class="rtitle">${id === "new" ? "New recipe" : esc(this._modSettings[editing].data.name || "Recipe")}</h2>
        <p class="small">When something happens, she says it, pushes it or runs something. Her quiet rules still hold: a recipe never wakes anyone.</p>
        ${this._moduleForm(editing)}</div>`;
    }
    const when = (x) => x.trigger === "time" ? `at ${esc(String(x.at || "").slice(0, 5))}`
      : `when ${esc(x.entity)}${x.to ? ` becomes ${esc(x.to)}` : x.below != null ? ` drops below ${esc(x.below)}` : x.above != null ? ` goes above ${esc(x.above)}` : " changes"}`;
    const does = (x) => [x.say ? `says “${esc(x.say)}”` : "", x.push ? "pushes" : "", (x.run || []).length ? `${x.ask ? "asks to run" : "runs"} ${esc(x.run.join(", "))}` : ""].filter(Boolean).join(", ");
    const list = r.recipes.length
      ? `<div class="grid">${r.recipes.map((x) => `<div class="card ${x.on ? "" : "absent"}">
          <div class="card-head">${this._icon("mdi:chef-hat", x.name)}<h3>${esc(x.name)}</h3></div>
          <p class="small">${when(x)}: ${does(x)}</p>
          <div class="row"><label class="switch"><input type="checkbox" data-recipe="toggle" data-id="${esc(x.id)}" ${x.on ? "checked" : ""}><span>${x.on ? "On" : "Off"}</span></label>
          <button class="plain small-button" data-recipe="edit" data-id="${esc(x.id)}">Edit</button>
          <button class="plain small-button" data-recipe="run" data-id="${esc(x.id)}">Try</button>
          <button class="plain small-button" data-recipe="share" data-id="${esc(x.id)}">Share</button>
          <button class="plain small-button" data-recipe="delete" data-id="${esc(x.id)}">Delete</button></div></div>`).join("")}</div>`
      : `<p class="empty">No recipes yet. A recipe is a little rule: "when the dryer's power drops below 5 W for 2 minutes, say the laundry is done where people are".</p>`;
    return `<div class="row recipe-actions"><button data-recipe="edit" data-id="new">New recipe</button>
      <button class="plain" data-recipe="paste" data-id="">Paste a recipe</button></div>${list}`;
  }

  _moduleForm(key) {
    const form = this._modSettings?.[key];
    if (!form) return "";
    const body = this._haForm
      ? ""
      : form.schema
          .map((item) => {
            const [kind, config] = Object.entries(item.selector || { text: {} })[0];
            return this._field({ key: item.name, kind, config: config || {}, required: !!item.required,
              value: form.data[item.name], label: form.labels[item.name], help: form.helps[item.name] });
          })
          .join("");
    return `<div class="modform" data-modform="${esc(key)}">${body}
      <div class="save"><button data-modsave="${esc(key)}" ${this._busy ? "disabled" : ""}>Save</button></div></div>`;
  }

  _mountModuleForms() {
    if (!this._haForm) return;
    for (const box of this.shadowRoot.querySelectorAll("[data-modform]")) {
      const key = box.dataset.modform;
      const found = this._modSettings[key];
      const form = document.createElement("ha-form");
      form.hass = this._hass;
      form.schema = found.schema;
      form.data = found.data;
      form.computeLabel = (item) => found.labels[item.name] || item.name;
      form.computeHelper = (item) => found.helps[item.name] || "";
      form.addEventListener("value-changed", (ev) => {
        found.data = ev.detail.value;
        form.data = ev.detail.value;
      });
      box.prepend(form);
    }
  }

  _modules(d) {
    const open = this._moduleView && d.modules.find((m) => m.domain === this._moduleView);
    if (open) return this._moduleScreen(open);
    if (!d.modules.length) return `<p class="empty">No modules installed yet. Find some in the marketplace below.</p>${this._marketplace()}`;
    const updates = (this._market?.offers || []).filter((o) => o.installed && o.installed !== o.ref && !o.local).length;
    const all = updates
      ? `<div class="update-all"><span>${updates} update${updates > 1 ? "s" : ""} available</span>
         <button data-market="update_all" ${this._busy ? "disabled" : ""}>Update all</button></div>` : "";
    return `${all}<div class="grid">${d.modules
      .map(
        (m) => `<div class="card clickable ${m.available ? "" : "absent"}" data-open-module="${esc(m.domain)}" title="Open ${esc(m.name)}">
          <div class="card-head">${this._icon(m.icon || (m.kind === "add-on" ? "mdi:puzzle" : "mdi:puzzle-outline"), m.name, m.image)}<h3>${esc(m.name)}</h3><span class="kind">${m.kind}</span></div>
          <p class="small">${esc(m.what) || "&nbsp;"}${m.version ? ` · ${esc(m.version)}` : ""}</p>
          ${m.broken ? `<p class="small broken">Broken: ${esc(m.broken)}</p>` : ""}
          ${(m.found || []).length ? `<div class="small found">${m.found.map((n) => `<span class="chip">✓ ${esc(n)}</span>`).join(" ")}</div>` : ""}
          ${
            m.broken ? "" : m.available
              ? `<div class="row"><label class="switch"><input type="checkbox" data-module="${esc(m.domain)}" ${m.on ? "checked" : ""}><span>${m.on ? "On" : "Off"}</span></label>
                 <button class="plain small-button" data-modsettings="${esc(m.domain)}">${m.settings ? "Settings" : "Open"}</button></div>`
              : `<p class="small">Not active yet: open it to see what it needs.</p>
                 <button class="plain small-button" data-modsettings="${esc(m.domain)}">${m.settings ? "Settings" : "Open"}</button>`
          }
        </div>`
      )
      .join("")}</div>${this._marketplace()}`;
  }

  _render() {
    const d = this._data;
    const tabs = [
      ["activity", "Activity"],
      ["rooms", "Rooms"],
      ["people", "Residents"],
      ["habits", "Habits"],
      ["modules", "Modules"],
      ["recipes", "Recipes"],
      ["settings", "Settings"],
    ];
    let body = "";
    if (this._error) body = `<p class="error">${esc(this._error)}</p>`;
    else if (!d) body = `<p class="empty">Loading.</p>`;
    else if (!d.loaded) body = `<p class="empty">GLaDOS is not loaded.</p>`;
    else {
      const index = tabs.findIndex(([key]) => key === this._tab) + 1;
      const content = {
        activity: () => this._activity(d),
        rooms: () => this._rooms(d),
        people: () => this._people(d),
        habits: () => this._habits(d),
        modules: () => this._modules(d),
        recipes: () => this._recipesTab(),
        settings: () => this._settingsTab(),
      }[this._tab]();
      const brain = d.brain_down
        ? `<span class="status down">Central core offline. Backup systems in control.</span>`
        : `<span class="status up">Central core online</span>`;
      const quiet = d.quiet_until ? `<span class="status quiet">Quiet until ${esc(d.quiet_until)}</span>` : "";
      const out = d.today.out.length ? ` · out today: ${esc(d.today.out.join(", "))}` : "";
      body = `<div class="board">
        <div class="facts"><span>${esc(d.now)}</span><span>said ${d.spoke} · held ${d.held} since the start</span>
        <span>house empty ${d.today.empty_minutes} min today${out}</span>${brain}${quiet}</div>
        ${this._notice ? `<p class="notice">${esc(this._notice)}</p>` : ""}
        ${this._chamber(index, tabs[index - 1][1], content)}</div>`;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <div class="page">
        <header class="top">
          <div class="mark" aria-hidden="true"><span></span></div>
          <div><h1>GLaDOS</h1><p>Facility status board</p></div>
        </header>
        <nav>${tabs
          .map(([key, label], i) => `<button class="tab ${key === this._tab ? "on" : ""}" data-tab="${key}"><span>${String(i + 1).padStart(2, "0")}</span>${label}</button>`)
          .join("")}</nav>
        ${body}
      </div>`;
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((el) =>
      el.addEventListener("click", () => {
        this._tab = el.dataset.tab;
        this._notice = "";
        this._moduleView = null;
        if (this._tab === "settings" && !this._settings) this._loadSettings();
        if (this._tab === "modules" && !this._market) this._loadMarket();
        if (this._tab === "recipes" && !this._recipes) this._loadRecipes();
        this._render();
      })
    );
    this._mountForms();
    this._mountModuleForms();
    this.shadowRoot.querySelectorAll("[data-modsettings]").forEach((el) =>
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._openModule(el.dataset.modsettings);
      })
    );
    this.shadowRoot.querySelectorAll("[data-open-module]").forEach((el) =>
      el.addEventListener("click", (ev) => {
        if (ev.target.closest("label, input, button, a")) return; // the switch stays a switch
        this._openModule(el.dataset.openModule);
      })
    );
    this.shadowRoot.querySelectorAll("[data-recipe]").forEach((el) =>
      el.addEventListener(el.tagName === "INPUT" ? "change" : "click", () => {
        if (el.dataset.recipe === "edit") this._editRecipe(el.dataset.id);
        else this._recipeAction(el.dataset.recipe, el.dataset.id);
      })
    );
    this.shadowRoot.querySelectorAll("[data-back]").forEach((el) =>
      el.addEventListener("click", () => this._closeModule())
    );
    this.shadowRoot.querySelectorAll("[data-modsave]").forEach((el) =>
      el.addEventListener("click", () => this._saveModuleSettings(el.dataset.modsave))
    );
    this.shadowRoot.querySelectorAll("details[data-open]").forEach((el) =>
      el.addEventListener("toggle", () => {
        this._open = this._open || new Set(this._settings.sections.slice(0, 1).map((s) => s.name));
        if (el.open) this._open.add(el.dataset.open);
        else this._open.delete(el.dataset.open);
      })
    );
    this.shadowRoot.querySelectorAll("form[data-section]").forEach((form) =>
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._saveSection(form);
      })
    );
    this.shadowRoot.querySelectorAll("form.add").forEach((form) =>
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._addSource(form.querySelector("input"));
      })
    );
    this.shadowRoot.querySelectorAll("[data-refresh]").forEach((el) =>
      el.addEventListener("click", () => this._loadMarket(true))
    );
    this.shadowRoot.querySelectorAll("[data-market]").forEach((el) =>
      el.addEventListener("click", () => this._market_do(el.dataset.market, el))
    );
    this.shadowRoot.querySelectorAll("[data-module]").forEach((el) =>
      el.addEventListener("change", () => this._module(el.dataset.module, el.checked))
    );
    this.shadowRoot.querySelectorAll("[data-habit]").forEach((el) =>
      el.addEventListener("click", () => this._habit(el.dataset.habit, el.dataset.action))
    );
  }
}

const STYLE = `
:host { --g-bg: var(--primary-background-color, #f7f7f5); --g-card: var(--card-background-color, #fff);
  --g-text: var(--primary-text-color, var(--g-text)); --g-muted: var(--secondary-text-color, var(--g-muted));
  --g-line: var(--divider-color, var(--g-line)); --g-soft: color-mix(in srgb, var(--g-line) 45%, transparent);
  display: block; min-height: 100vh; background: var(--g-bg); color: var(--g-text);
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; }
.page { max-width: 1080px; margin: 0 auto; padding: 32px 24px 64px; }
.top { display: flex; align-items: center; gap: 18px; padding-bottom: 20px; border-bottom: 1px solid var(--g-line); }
.top h1 { margin: 0; font-size: 28px; letter-spacing: 0.18em; font-weight: 300; }
.top p { margin: 2px 0 0; color: var(--g-muted); font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase; }
.mark { width: 44px; height: 44px; border-radius: 50%; border: 2px solid var(--g-text); display: grid; place-items: center; }
.mark span { width: 16px; height: 16px; border-radius: 50%; background: ${ORANGE}; box-shadow: 0 0 0 4px var(--g-bg), 0 0 0 5px ${BLUE}; }
nav { display: flex; flex-wrap: wrap; gap: 0; margin: 20px 0; border: 1px solid var(--g-line); background: var(--g-card); }
.tab { flex: 1 1 auto; border: 0; border-right: 1px solid var(--g-soft); background: none; padding: 12px 16px; font: inherit;
  font-size: 14px; cursor: pointer; color: var(--g-text); text-align: left; }
.tab:last-child { border-right: 0; }
.tab span { display: block; font-size: 11px; color: var(--g-muted); letter-spacing: 0.1em; }
.tab.on { color: var(--g-text); box-shadow: inset 0 -3px 0 ${ORANGE}; }
.facts { display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 13px; color: var(--g-muted); margin-bottom: 16px; }
.status { padding: 0 8px; border-left: 3px solid; }
.status.up { border-color: ${BLUE}; } .status.down { border-color: ${ORANGE}; color: var(--g-text); }
.status.quiet { border-color: var(--g-muted); }
.chamber { background: var(--g-card); border: 1px solid var(--g-line); }
.chamber > header { display: flex; align-items: baseline; gap: 14px; padding: 16px 20px; border-bottom: 1px solid var(--g-soft); }
.number { font-size: 34px; font-weight: 200; color: ${BLUE}; line-height: 1; }
.chamber h2 { margin: 0; font-size: 15px; font-weight: 500; letter-spacing: 0.14em; text-transform: uppercase; }
.log { list-style: none; margin: 0; padding: 0; }
.log li { display: grid; grid-template-columns: 56px 92px 1fr auto; gap: 12px; padding: 12px 20px;
  border-bottom: 1px solid var(--g-soft); align-items: start; font-size: 14px; }
.log li.quiet { color: var(--g-muted); }
.time { font-variant-numeric: tabular-nums; color: var(--g-muted); }
.voice { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; padding-top: 2px; }
.voice.her { color: ${ORANGE}; } .voice.announcer { color: ${BLUE}; }
.after { margin-top: 4px; color: var(--g-text); font-style: italic; }
.tag { justify-self: end; font-size: 11px; white-space: nowrap; padding: 2px 8px; border: 1px solid var(--g-line); border-radius: 2px; }
.tag.held { border-color: #e8c9a6; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); }
.card { background: var(--g-card); padding: 16px 20px; min-height: 96px; box-shadow: 0 0 0 0.5px var(--g-soft); }
.card.absent { color: var(--g-muted); }
.card-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.card h3 { margin: 0 0 6px; font-size: 15px; font-weight: 500; }
.card p { margin: 4px 0; font-size: 14px; }
.small { font-size: 12px !important; color: var(--g-muted); }
.state, .kind { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--g-muted); }
.state.occupied { color: ${BLUE}; } .state.asleep, .state.in-bed { color: ${ORANGE}; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { text-align: left; font-weight: 500; font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--g-muted); }
th, td { padding: 10px 20px; border-bottom: 1px solid var(--g-soft); }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 8px; }
.dot.home { background: ${BLUE}; } .dot.away { border: 1px solid var(--g-muted); }
.actions { text-align: right; white-space: nowrap; }
button[data-habit] { font: inherit; font-size: 12px; padding: 4px 10px; margin-left: 6px; cursor: pointer;
  background: var(--g-card); border: 1px solid ${BLUE}; color: ${BLUE}; border-radius: 2px; }
button[data-habit].plain { border-color: var(--g-line); color: var(--g-muted); }
.switch { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; margin-top: 8px; }
.switch input { accent-color: ${ORANGE}; width: 16px; height: 16px; }
.empty, .error { padding: 20px; color: var(--g-muted); }
.error { color: #b5532a; }
.notice { margin: 0 0 12px; padding: 10px 14px; background: var(--g-card); border-left: 3px solid ${BLUE}; font-size: 14px; }
.broken { color: #b5532a !important; }
details { border-bottom: 1px solid var(--g-soft); }
summary { cursor: pointer; padding: 14px 20px; font-size: 15px; list-style: none; display: flex; gap: 12px; align-items: baseline; }
summary::-webkit-details-marker { display: none; }
summary .num { color: ${BLUE}; font-weight: 300; font-size: 20px; }
details[open] summary { box-shadow: inset 3px 0 0 ${ORANGE}; }
form[data-section] { padding: 0 20px 16px; }
.field { padding: 12px 0; border-top: 1px solid var(--g-soft); }
.field > label { display: block; font-size: 14px; margin-bottom: 6px; }
.field .opt { color: var(--g-muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; }
.field.check label { font-size: 14px; display: flex; gap: 8px; align-items: center; }
.field input:not([type=checkbox]), .field select, .field textarea, form.add input {
  font: inherit; font-size: 14px; padding: 7px 10px; border: 1px solid var(--g-line); border-radius: 2px; background: var(--g-card); width: min(100%, 420px); box-sizing: border-box; }
.field input[type=number] { width: 120px; }
.field input[type=checkbox] { accent-color: ${ORANGE}; width: 16px; height: 16px; }
.unit { color: var(--g-muted); font-size: 13px; }
.many { display: inline-flex; gap: 6px; margin: 0 14px 6px 0; font-size: 14px; }
.help { margin: 6px 0 0; font-size: 12px; color: var(--g-muted); max-width: 680px; }
.help.section { padding: 0 20px; }
.save { padding-top: 12px; }
.save button, form.add button, button[data-market] {
  font: inherit; font-size: 13px; padding: 7px 14px; cursor: pointer; background: ${BLUE}; color: var(--g-card); border: 1px solid ${BLUE}; border-radius: 2px; }
button.plain { background: var(--g-card) !important; color: var(--g-text) !important; border-color: var(--g-line) !important; }
.market-head { padding: 16px 20px 0; border-top: 1px solid var(--g-soft); }
.market-head h3 { margin: 0 0 8px; font-size: 13px; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 500; }
.warning { margin: 0 0 12px; font-size: 13px; padding: 10px 12px; border-left: 3px solid ${ORANGE}; background: color-mix(in srgb, ${ORANGE} 12%, var(--g-card)); max-width: 760px; }
form.add { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.offer { display: flex; flex-wrap: wrap; gap: 10px 16px; justify-content: space-between; align-items: center;
  padding: 12px 20px; border-top: 1px solid var(--g-soft); }
.offer .what { flex: 1 1 240px; }
.icon { --mdc-icon-size: 26px; width: 26px; height: 26px; color: ${BLUE}; flex: none; }
.icon.picture { width: 30px; height: 30px; }
.mhead .icon.picture { width: 48px; height: 48px; }
.icon.letter { display: inline-grid; place-items: center; border: 1.5px solid ${BLUE}; border-radius: 50%;
  font-size: 13px; width: 24px; height: 24px; }
.card-head { gap: 10px; align-items: center; }
.card-head h3 { flex: 1; }
.row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.small-button { font: inherit; font-size: 12px; padding: 4px 10px; cursor: pointer; border: 1px solid var(--g-line); border-radius: 2px; }
.needs { margin: 6px 0 0; }
.needs ul { margin: 2px 0 0; padding-left: 18px; }
.needs a { color: ${BLUE}; text-decoration: none; }
.needs a.hacs { font-size: 11px; border: 1px solid ${BLUE}; padding: 0 6px; border-radius: 2px; margin-left: 4px; white-space: nowrap; }
details.setup { border: 0; margin-top: 4px; }
details.setup summary { padding: 2px 0; font-size: 12px; color: ${BLUE}; box-shadow: none !important; }
details.setup .steps { white-space: pre-wrap; font-size: 13px; color: var(--g-text); background: var(--g-bg);
  padding: 10px 12px; border-left: 3px solid ${BLUE}; margin: 4px 0 8px; }
.modform { margin-top: 4px; }
.card.clickable { cursor: pointer; }
.update-all { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 10px 0; padding: 10px 14px; border: 1px solid ${BLUE}; border-radius: 8px; }
.found { margin: 6px 0; }
.found .chip { display: inline-block; padding: 1px 8px; margin: 2px 2px 0 0; border: 1px solid ${BLUE}; color: ${BLUE}; border-radius: 10px; font-size: 12px; }
.works { margin: 6px 0; color: var(--g-muted); }
.recipe-actions { margin: 4px 0 16px; gap: 10px; }
.recipe-actions button { font: inherit; font-size: 13px; padding: 7px 14px; cursor: pointer; border-radius: 2px; }
.rtitle { margin: 0 0 4px; font-size: 22px; font-weight: 400; }
.card.clickable:hover { box-shadow: inset 3px 0 0 ${ORANGE}; }
.mscreen { padding: 16px 20px 24px; }
.mscreen .back { font: inherit; font-size: 13px; padding: 5px 12px; cursor: pointer; border: 1px solid var(--g-line); margin-bottom: 14px; }
.mhead { display: flex; gap: 14px; align-items: center; }
.mhead .icon { --mdc-icon-size: 40px; width: 40px; height: 40px; }
.mhead .icon.picture { width: 30px; height: 30px; }
.mhead .icon.picture { width: 48px; height: 48px; }
.icon.letter { width: 38px; height: 38px; font-size: 18px; }
.mhead h2 { margin: 0; font-size: 22px; font-weight: 400; }
.mhead p { margin: 2px 0 0; }
.mhead a, .mscreen a { color: ${BLUE}; text-decoration: none; }
.mscreen .row { margin: 12px 0 4px; }
.mscreen .row button { font: inherit; font-size: 13px; padding: 7px 14px; cursor: pointer; border-radius: 2px; }
.msection { border-top: 1px solid var(--g-soft); margin-top: 18px; padding-top: 6px; }
.msection h3 { font-size: 12px; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 500; color: var(--g-muted); margin: 12px 0 6px; }
.msection .steps { white-space: pre-wrap; font-size: 14px; background: var(--g-bg); padding: 12px 14px; border-left: 3px solid ${BLUE}; }
.offer .actions { display: flex; gap: 8px; align-items: center; }
.market a { color: ${BLUE}; text-decoration: none; }
.sources, .problems { margin: 4px 20px 16px; padding-left: 18px; font-size: 13px; color: var(--g-muted); }
.pad { padding: 0 20px; }
@media (max-width: 640px) {
  .log li { grid-template-columns: 48px 1fr; }
  .log li .voice, .log li .line, .log li .tag { grid-column: 2; }
  .log li .tag { justify-self: start; }
  .log li .time { grid-row: 1 / span 3; }
  .people th:nth-child(4), .people td:nth-child(4), .people th:nth-child(5), .people td:nth-child(5) { display: none; }
  th, td { padding: 10px 12px; }
}
`;

// A browser keeps the first definition of an element name for the life of the page, so
// an app left open would keep showing the old page after an update. Each version
// defines its own name (the one panel.py registers), and the newest one wins.
const VERSION = new URL(import.meta.url).searchParams.get("v") || "dev";
const NAME = `glados-panel-${VERSION.replace(/[^a-z0-9]/gi, "-").toLowerCase()}`;
if (!customElements.get(NAME)) customElements.define(NAME, class extends GladosPanel {});
if (!customElements.get("glados-panel")) customElements.define("glados-panel", class extends GladosPanel {});
