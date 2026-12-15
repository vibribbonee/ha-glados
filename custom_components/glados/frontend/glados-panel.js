// Her page in the Home Assistant sidebar. One web component, no build step.
// The look: a test facility's notice board. White, thin grey rules, numbered
// chambers, one orange and one blue accent. Our own drawing and words.

const ORANGE = "#f28c28";
const BLUE = "#2f8fd8";

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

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
    this._timer = setInterval(() => this._load(), 30000);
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

  _modules(d) {
    if (!d.modules.length) return `<p class="empty">No modules or add-ons.</p>`;
    return `<div class="grid">${d.modules
      .map(
        (m) => `<div class="card ${m.available ? "" : "absent"}">
          <div class="card-head"><h3>${esc(m.name)}</h3><span class="kind">${m.kind}</span></div>
          <p class="small">${esc(m.what) || "&nbsp;"}</p>
          ${
            m.available
              ? `<label class="switch"><input type="checkbox" data-module="${esc(m.domain)}" ${m.on ? "checked" : ""}><span>${m.on ? "On" : "Off"}</span></label>`
              : `<p class="small">Not in this house: the integration it reads is missing.</p>`
          }
        </div>`
      )
      .join("")}</div>`;
  }

  _render() {
    const d = this._data;
    const tabs = [
      ["activity", "Activity"],
      ["rooms", "Rooms"],
      ["people", "Residents"],
      ["habits", "Habits"],
      ["modules", "Modules"],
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
      }[this._tab]();
      const brain = d.brain_down
        ? `<span class="status down">Central core offline. Backup systems in control.</span>`
        : `<span class="status up">Central core online</span>`;
      const quiet = d.quiet_until ? `<span class="status quiet">Quiet until ${esc(d.quiet_until)}</span>` : "";
      const out = d.today.out.length ? ` · out today: ${esc(d.today.out.join(", "))}` : "";
      body = `<div class="board">
        <div class="facts"><span>${esc(d.now)}</span><span>said ${d.spoke} · held ${d.held} since the start</span>
        <span>house empty ${d.today.empty_minutes} min today${out}</span>${brain}${quiet}</div>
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
        this._render();
      })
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
:host { display: block; min-height: 100vh; background: #f7f7f5; color: #1d1d1b;
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; }
.page { max-width: 1080px; margin: 0 auto; padding: 32px 24px 64px; }
.top { display: flex; align-items: center; gap: 18px; padding-bottom: 20px; border-bottom: 1px solid #c9c9c4; }
.top h1 { margin: 0; font-size: 28px; letter-spacing: 0.18em; font-weight: 300; }
.top p { margin: 2px 0 0; color: #6b6b66; font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase; }
.mark { width: 44px; height: 44px; border-radius: 50%; border: 2px solid #1d1d1b; display: grid; place-items: center; }
.mark span { width: 16px; height: 16px; border-radius: 50%; background: ${ORANGE}; box-shadow: 0 0 0 4px #f7f7f5, 0 0 0 5px ${BLUE}; }
nav { display: flex; flex-wrap: wrap; gap: 0; margin: 20px 0; border: 1px solid #c9c9c4; background: #fff; }
.tab { flex: 1 1 auto; border: 0; border-right: 1px solid #e3e3df; background: none; padding: 12px 16px; font: inherit;
  font-size: 14px; cursor: pointer; color: #4a4a46; text-align: left; }
.tab:last-child { border-right: 0; }
.tab span { display: block; font-size: 11px; color: #9a9a94; letter-spacing: 0.1em; }
.tab.on { color: #1d1d1b; box-shadow: inset 0 -3px 0 ${ORANGE}; }
.facts { display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 13px; color: #6b6b66; margin-bottom: 16px; }
.status { padding: 0 8px; border-left: 3px solid; }
.status.up { border-color: ${BLUE}; } .status.down { border-color: ${ORANGE}; color: #1d1d1b; }
.status.quiet { border-color: #9a9a94; }
.chamber { background: #fff; border: 1px solid #c9c9c4; }
.chamber > header { display: flex; align-items: baseline; gap: 14px; padding: 16px 20px; border-bottom: 1px solid #e3e3df; }
.number { font-size: 34px; font-weight: 200; color: ${BLUE}; line-height: 1; }
.chamber h2 { margin: 0; font-size: 15px; font-weight: 500; letter-spacing: 0.14em; text-transform: uppercase; }
.log { list-style: none; margin: 0; padding: 0; }
.log li { display: grid; grid-template-columns: 56px 92px 1fr auto; gap: 12px; padding: 12px 20px;
  border-bottom: 1px solid #efefec; align-items: start; font-size: 14px; }
.log li.quiet { color: #8a8a84; }
.time { font-variant-numeric: tabular-nums; color: #6b6b66; }
.voice { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; padding-top: 2px; }
.voice.her { color: ${ORANGE}; } .voice.announcer { color: ${BLUE}; }
.after { margin-top: 4px; color: #4a4a46; font-style: italic; }
.tag { justify-self: end; font-size: 11px; white-space: nowrap; padding: 2px 8px; border: 1px solid #d8d8d3; border-radius: 2px; }
.tag.held { border-color: #e8c9a6; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); }
.card { background: #fff; padding: 16px 20px; min-height: 96px; box-shadow: 0 0 0 0.5px #e3e3df; }
.card.absent { color: #9a9a94; }
.card-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.card h3 { margin: 0 0 6px; font-size: 15px; font-weight: 500; }
.card p { margin: 4px 0; font-size: 14px; }
.small { font-size: 12px !important; color: #6b6b66; }
.state, .kind { font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #6b6b66; }
.state.occupied { color: ${BLUE}; } .state.asleep, .state.in-bed { color: ${ORANGE}; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { text-align: left; font-weight: 500; font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: #6b6b66; }
th, td { padding: 10px 20px; border-bottom: 1px solid #efefec; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 8px; }
.dot.home { background: ${BLUE}; } .dot.away { border: 1px solid #9a9a94; }
.actions { text-align: right; white-space: nowrap; }
button[data-habit] { font: inherit; font-size: 12px; padding: 4px 10px; margin-left: 6px; cursor: pointer;
  background: #fff; border: 1px solid ${BLUE}; color: ${BLUE}; border-radius: 2px; }
button[data-habit].plain { border-color: #c9c9c4; color: #6b6b66; }
.switch { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; margin-top: 8px; }
.switch input { accent-color: ${ORANGE}; width: 16px; height: 16px; }
.empty, .error { padding: 20px; color: #6b6b66; }
.error { color: #b5532a; }
@media (max-width: 640px) {
  .log li { grid-template-columns: 48px 1fr; }
  .log li .voice, .log li .line, .log li .tag { grid-column: 2; }
  .log li .tag { justify-self: start; }
  .log li .time { grid-row: 1 / span 3; }
  .people th:nth-child(4), .people td:nth-child(4), .people th:nth-child(5), .people td:nth-child(5) { display: none; }
  th, td { padding: 10px 12px; }
}
`;

customElements.define("glados-panel", GladosPanel);
