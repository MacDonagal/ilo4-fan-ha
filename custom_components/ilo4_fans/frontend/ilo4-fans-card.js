// Carte iLO4 Fan Controller : reprend l'écran de l'ancienne appli web.
// Usage : type: custom:ilo4-fans-card
const PRESETS = [
  ["Silencieux", 35],
  ["Normal", 60],
  ["Turbo", 90],
];
const MODES = {
  min: ["Plancher", "L'iLO peut toujours accélérer si un composant chauffe."],
  lock: ["Figé", "Attention : la régulation thermique de l'iLO est désactivée."],
};
const TEMPS = [
  ["inlet_temperature", "Entrée d'air"],
  ["hottest_cpu", "CPU"],
  ["raid_controller_temperature", "RAID"],
  ["thermal_margin", "Marge"],
];
const MIN = 35; // comme SLIDER_MIN dans const.py : l'iLO ne descend pas plus bas
const clamp = (v) => Math.min(100, Math.max(MIN, Math.round(Number(v)) || MIN));

const STYLE = `
  .body { padding: 0 16px 16px; display: grid; gap: 16px; }
  .temps { display: grid; grid-template-columns: repeat(auto-fit, minmax(72px, 1fr)); gap: 8px; }
  .temps button { all: unset; cursor: pointer; }
  .temps button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .temps span { display: block; font-size: 12px; color: var(--secondary-text-color); }
  .temps strong { font-size: 20px; font-weight: 500; font-variant-numeric: tabular-nums; }
  .alert { padding: 12px; border-radius: 8px; color: var(--primary-text-color);
    background: color-mix(in srgb, var(--error-color) 18%, transparent); }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .row > .push { margin-left: auto; }
  .hint { margin: 0; font-size: 13px; color: var(--secondary-text-color); }
  .hint.warn { color: var(--error-color); }
  .btn { font: inherit; min-height: 40px; padding: 0 14px; cursor: pointer; border-radius: 8px;
    border: 1px solid var(--divider-color); background: transparent; color: var(--primary-text-color); }
  .btn:hover:not(:disabled) { background: var(--secondary-background-color); }
  .btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .btn[aria-pressed="true"], .btn.main { background: var(--primary-color);
    border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  .btn:disabled { opacity: .5; cursor: default; }
  .fan { display: grid; grid-template-columns: 24px 1fr 64px 52px; gap: 10px; align-items: center;
    min-height: 40px; }
  .fan input[type=range] { width: 100%; margin: 0; accent-color: var(--primary-color); }
  .fan input[type=number] { font: inherit; width: 100%; box-sizing: border-box; padding: 6px;
    border-radius: 6px; border: 1px solid var(--divider-color); background: transparent;
    color: var(--primary-text-color); }
  .fan .real { text-align: right; font-variant-numeric: tabular-nums; color: var(--secondary-text-color); }
  .fan .real.bad { color: var(--error-color); font-weight: 600; }
  label.all { display: flex; gap: 8px; align-items: center; min-height: 40px; cursor: pointer; }
`;

class Ilo4FansCard extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._mode = "min";
    this._all = true;
    this._busy = false;
    this._values = null; // vitesses en cours d'édition, null = suivre l'iLO
  }

  getCardSize() {
    return 9;
  }

  static getStubConfig() {
    return {};
  }

  set hass(hass) {
    this._hass = hass;
    const mine = Object.values(hass.entities).filter((e) => e.platform === "ilo4_fans");
    this._ids = Object.fromEntries(
      mine.filter((e) => e.translation_key !== "fan").map((e) => [e.translation_key, e.entity_id])
    );
    this._fans = mine
      .filter((e) => e.translation_key === "fan")
      .map((e) => hass.states[e.entity_id])
      .filter((s) => s && s.attributes.fan_index !== undefined)
      .sort((a, b) => a.attributes.fan_index - b.attributes.fan_index);
    if (!this.shadowRoot || this._count !== this._fans.length) this._build();
    this._refresh();
  }

  _state(key) {
    return this._hass.states[this._ids[key]];
  }

  // Point de départ des curseurs : le plancher demandé, sinon la vitesse mesurée.
  // Partir de la mesure poserait un plancher trop haut pendant une pointe de l'iLO.
  _speed(fan) {
    const floor = Number.parseInt(this._state("fans_floor")?.state, 10);
    return clamp(Number.isNaN(floor) ? fan.state : floor);
  }

  _build() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._count = this._fans.length;
    this._values = null;
    const title = this._config.title ?? "Ventilateurs du serveur";
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="body">
          <div class="alert" role="alert" hidden></div>
          <div class="temps">${TEMPS.map(
            ([key, name]) => `<button type="button" data-temp="${key}"><span>${name}</span><strong>–</strong></button>`
          ).join("")}</div>
          <div>
            <div class="row" role="group" aria-label="Mode">${Object.entries(MODES)
              .map(([k, [name]]) => `<button type="button" class="btn" data-mode="${k}">${name}</button>`)
              .join("")}</div>
            <p class="hint" id="mode-hint" style="margin-top:8px"></p>
          </div>
          <div class="row">
            <label class="all"><input type="checkbox" checked> Régler ensemble</label>
            <div class="row push">${PRESETS.map(
              ([name, v]) => `<button type="button" class="btn" data-preset="${v}" title="${v} %">${name}</button>`
            ).join("")}</div>
          </div>
          <div class="fans">${this._fans
            .map(
              (_, i) => `<div class="fan"><span>${i + 1}</span>
                <input type="range" min="${MIN}" max="100" data-fan="${i}" aria-label="Ventilateur ${i + 1}, curseur">
                <input type="number" min="${MIN}" max="100" data-fan="${i}" aria-label="Ventilateur ${i + 1}, pourcentage">
                <span class="real" title="Vitesse mesurée"></span></div>`
            )
            .join("")}</div>
          <p class="hint" id="empty" hidden>Aucun ventilateur : l'intégration iLO4 est-elle configurée ?</p>
          <div class="row">
            <button type="button" class="btn main" data-do="apply">Appliquer</button>
            <button type="button" class="btn" data-do="reset">Annuler</button>
            <button type="button" class="btn push" data-do="unlock">Rendre la main à l'iLO</button>
          </div>
          <p class="hint" id="status" role="status"></p>
        </div>
      </ha-card>`;
    const root = this.shadowRoot;
    root.querySelector("ha-card").header = title;
    root.querySelectorAll("[data-temp]").forEach((el) => {
      el.onclick = () => {
        const entityId = this._ids[el.dataset.temp];
        if (!entityId) return;
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })
        );
      };
    });
    root.querySelectorAll("[data-mode]").forEach((el) => {
      el.onclick = () => {
        this._mode = el.dataset.mode;
        this._refresh();
      };
    });
    const all = root.querySelector("label.all input");
    all.checked = this._all;
    all.onchange = () => {
      this._all = all.checked;
    };
    root.querySelectorAll("[data-preset]").forEach((el) => {
      el.onclick = () => {
        this._values = this._fans.map(() => Number(el.dataset.preset));
        this._refresh();
      };
    });
    root.querySelectorAll("[data-fan]").forEach((el) => {
      // Le champ texte n'est validé qu'à la sortie, sinon « 45 » devient « 35 » dès le « 4 »
      const event = el.type === "range" ? "oninput" : "onchange";
      el[event] = () => this._edit(Number(el.dataset.fan), clamp(el.value));
    });
    root.querySelector("[data-do=apply]").onclick = () => this._apply();
    root.querySelector("[data-do=unlock]").onclick = () =>
      this._call("unlock", {}, "L'iLO a repris la main. Un plancher déjà posé reste actif.");
    root.querySelector("[data-do=reset]").onclick = () => {
      this._values = null;
      this._refresh();
    };
  }

  _edit(index, value) {
    const current = this._values ?? this._fans.map((f) => this._speed(f));
    this._values = current.map((v, i) => (this._all || i === index ? value : v));
    this._refresh();
  }

  _apply() {
    const speeds = this._values ?? this._fans.map((f) => this._speed(f));
    if (
      this._mode === "lock" &&
      !confirm("Figer les ventilateurs ? L'iLO ne pourra plus accélérer en cas de surchauffe.")
    )
      return;
    this._call("set_speeds", { speeds, mode: this._mode }, "Réglage appliqué. L'iLO peut monter très haut quelques minutes avant de redescendre.");
  }

  async _call(service, data, done) {
    const status = this.shadowRoot.getElementById("status");
    this._busy = true;
    status.classList.remove("warn");
    status.textContent = "Envoi à l'iLO, 10 à 20 secondes…";
    this._refresh();
    try {
      // dernier argument : pas de second message d'erreur affiché par HA
      await this._hass.callService("ilo4_fans", service, data, undefined, false);
      status.textContent = done;
    } catch (err) {
      status.classList.add("warn");
      status.textContent = `Échec : ${err.message ?? err}`;
    } finally {
      this._busy = false;
      this._refresh();
    }
  }

  _refresh() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-temp]").forEach((el) => {
      const value = Number.parseFloat(this._state(el.dataset.temp)?.state);
      el.querySelector("strong").textContent = Number.isNaN(value) ? "–" : `${Math.round(value)} °C`;
    });

    const emergency = this._state("thermal_emergency");
    const alert = root.querySelector(".alert");
    alert.hidden = emergency?.state !== "on";
    const forced = emergency?.attributes.fans_forced
      ? "ventilateurs forcés à 100 %"
      : "ÉCHEC du passage des ventilateurs à 100 %, nouvel essai en cours";
    alert.textContent = `Urgence thermique, ${forced}. ${
      emergency?.attributes.reason ?? "Le danger est passé : applique un plancher pour débloquer."
    }`;

    root.querySelectorAll("[data-mode]").forEach((el) => {
      el.setAttribute("aria-pressed", String(el.dataset.mode === this._mode));
    });
    const hint = root.getElementById("mode-hint");
    hint.textContent = MODES[this._mode][1];
    hint.classList.toggle("warn", this._mode === "lock");

    this._fans.forEach((fan, i) => {
      const value = this._values?.[i] ?? this._speed(fan);
      root.querySelectorAll(`[data-fan="${i}"]`).forEach((el) => {
        if (el !== root.activeElement || el.type === "range") el.value = value;
        el.disabled = this._busy;
      });
      const real = root.querySelectorAll(".real")[i];
      real.textContent = Number.isNaN(Number(fan.state)) ? "–" : `${fan.state} %`;
      real.classList.toggle("bad", fan.attributes.healthy === false);
    });
    root.getElementById("empty").hidden = this._fans.length > 0;
    root.querySelectorAll("[data-do], [data-preset]").forEach((el) => {
      el.disabled = this._busy || (!this._fans.length && el.dataset.do !== "unlock");
    });
    root.querySelector("[data-do=reset]").disabled = this._busy || !this._values;
  }
}

if (!customElements.get("ilo4-fans-card")) {
  customElements.define("ilo4-fans-card", Ilo4FansCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "ilo4-fans-card",
    name: "iLO4 Fan Controller",
    description: "Réglage des ventilateurs et températures du serveur",
  });
}
