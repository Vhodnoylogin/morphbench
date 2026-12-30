"use strict";

// Workspace navigation only reflects facade state. Mode and tab changes use the same
// App.invoke entry point as mesh controls; no hidden UI-only session is maintained here.
class WorkspaceUI {
  constructor(app) {
    this.app = app;
    this.bench = app.bench;
    this.modeNav = document.getElementById("mode-nav");
    this.tabNav = document.getElementById("mode-tabs");
    this.modes = [
      { id: "morphs", label: T.wsMorphs, note: T.wsMorphsNote,
        icon: ["M3 4h10M3 8h10M3 12h10", "M6 2v4M10 6v4M5 10v4"] },
      { id: "physics", label: T.wsPhysics, note: T.wsPhysicsNote,
        icon: ["M8 1v3M8 12v3M1 8h3M12 8h3", "M11.5 4.5a5 5 0 1 1-7 7M5 6l3 2 3-5"] },
    ];
    this.lastLayer = this.bench._payload.physics?.document?.kind || "havok";
    this.tabLabels = { ...layerNames, sliders: T.wsSliders, display: T.wsDisplay, edit: T.wsEdit,
      configuration: T.wsConfiguration, ranges: T.wsRanges, author: T.wsAuthor };
    this.modeButtons = new Map();
    this.addonButtons = new Map();
    this.tabButtons = new Map();
    if (!this.modeNav || !this.tabNav) return;
    this.modeNav.setAttribute("aria-label", T.wsModes);
    this.modeNav.setAttribute("role", "tablist");
    this.tabNav.setAttribute("aria-label", T.wsTabs);
    this.tabNav.setAttribute("role", "tablist");
    document.getElementById("model-panel").setAttribute("aria-label", T.wsModels);
    document.getElementById("panel").setAttribute("role", "tabpanel");
    document.getElementById("workspace-context").textContent = T.wsModels;
    document.getElementById("viewport-title").textContent = T.wsViewport;
    for (const mode of this.modes) {
      const enabled = this.bench.workspace_modes().includes(mode.id);
      const icon = el("span", { class: "mode-icon", "aria-hidden": "true" });
      // A fixed SVG template lets the HTML parser select its namespace without an URL in
      // the offline page. Path data below is static markup, never model or user content.
      const template = document.createElement("template");
      template.innerHTML = '<svg viewBox="0 0 16 16"></svg>';
      const svg = template.content.firstChild;
      for (const path of mode.icon) {
        const shape = document.createElementNS(svg.namespaceURI, "path");
        shape.setAttribute("d", path); svg.appendChild(shape);
      }
      icon.appendChild(svg);
      const button = el("button", { class: "mode-button", type: "button", role: "tab", "aria-controls": "panel", title: enabled ? mode.note : T.wsUnavailable,
        ...(!enabled ? { disabled: "disabled" } : {}), "aria-disabled": String(!enabled),
        "data-workspace-mode": mode.id, on: { click: () => mode.id==="physics" ? this.openLayer(this.lastLayer) : app.invoke("workspace_mode", mode.id) } },
      [icon, el("span", { text: mode.label }),
        !enabled ? el("span", { class: "mode-badge", text: T.wsWithheld }) : null]);
      this.modeButtons.set(mode.id, button);
      this.modeNav.appendChild(button);
    }
    this.modeNav.addEventListener("keydown", (event) => this.onNavigate(event,
      new Map([...this.modeButtons, ...Array.from(this.addonButtons, ([key, button]) => ["addon:" + (key === null ? "" : key), button])])));
    this.tabNav.addEventListener("keydown", (event) => this.onNavigate(event, this.tabButtons));
    this.refresh();
  }
  openLayer(layer) {
    this.app.invoke("workspace_mode", layer==="havok" ? "colliders" : "physics", layer);
  }
  setAddonTabs(buttons) {
    this.addonButtons = new Map(buttons);
    for (const button of this.addonButtons.values()) button.setAttribute("role", "tab");
    this.refresh();
  }
  onNavigate(event, buttons) {
    const entries = Array.from(buttons).filter(([, button]) => !button.disabled);
    const keys = entries.map(([key]) => key), nodes = entries.map(([, button]) => button);
    const index = nodes.indexOf(document.activeElement);
    if (index < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? keys.length - 1
      : (index + (event.key === "ArrowRight" ? 1 : -1) + keys.length) % keys.length;
    const button = buttons.get(keys[next]);
    button.click();
    button.focus();
  }
  refresh() {
    if (!this.modeNav || !this.tabNav) return;
    const state = this.bench.workspace_state();
    const physics = ["physics","colliders"].includes(state.mode);
    const mode = this.modes.find(item => item.id === (physics ? "physics" : state.mode)) || this.modes[0];
    if (physics) this.lastLayer = state.mode==="colliders" ? "havok" : this.bench.physics_kind();
    const tab = physics ? this.lastLayer : state.tab;
    const addons = this.app.addons, addonOpen = !!(addons && addons.opened);
    const addon = addonOpen && addons.entries.find((entry) => entry.id === addons.active);
    if (this.activeMode !== mode.id) {
      this.tabNav.textContent = "";
      this.tabButtons.clear();
      for (const name of physics ? PHYSICS_TABS : state.tabs) {
        const button = el("button", { class: "context-tab", type: "button", role: "tab",
          id: "workspace-tab-" + name, "aria-controls": "panel", text: this.tabLabels[name],
          on: { click: () => physics ? this.openLayer(name) : this.app.invoke("workspace_tab", name) } });
        this.tabButtons.set(name, button); this.tabNav.appendChild(button);
      }
      this.activeMode = mode.id;
    }
    for (const [id, button] of this.modeButtons) {
      const selected = !addonOpen && id === mode.id;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-pressed", String(selected));
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
    }
    for (const [id, button] of this.addonButtons) {
      const selected = addonOpen && id === addons.active;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-selected", String(selected));
      button.setAttribute("aria-pressed", String(selected));
      button.tabIndex = selected ? 0 : -1;
    }
    this.tabNav.hidden = addonOpen;
    for (const [id, button] of this.tabButtons) {
      const selected = id === tab;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
    }
    document.getElementById("panel").setAttribute("aria-labelledby", "workspace-tab-" + tab);
    const matches = (value, selected) => !value || value.split(/\s+/).includes(selected) || value === "common";
    for (const section of document.querySelectorAll("[data-mode], [data-tab]")) {
      section.hidden = !matches(section.getAttribute("data-mode"), state.mode) || !matches(section.getAttribute("data-tab"), state.tab);
    }
    document.body.setAttribute("data-workspace-mode", state.mode);
    document.body.setAttribute("data-workspace-addon", String(addonOpen));
    document.getElementById("workspace-context").textContent = T.wsModels;
    document.getElementById("workspace-description").textContent = addonOpen ? addon && addon.description || T.addonReadyNote : mode.note;
    document.getElementById("workspace-status").textContent = addonOpen ? T.wsPlugin : this.bench.is_open() ? T.wsReady : T.wsNoMesh;
    document.getElementById("viewport-mode").textContent = addonOpen ? addon && addon.name || T.addonTitle : mode.label;
    document.getElementById("inspector-title").textContent = physics ? this.tabLabels[tab] : mode.label;
    const hints={havok:T.edHavokKey,cbpc:T.edCbpcKey,fsmp:T.edFsmpKey};
    document.getElementById("inspector-description").textContent = physics ? hints[tab] : this.tabLabels[tab];
  }
}
