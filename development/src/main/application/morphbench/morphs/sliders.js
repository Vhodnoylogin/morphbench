"use strict";

// Keep the coefficient vector on the bench. Filtering only changes the visible controls.
class MorphSliders {
  constructor(app) {
    this.app = app;
    this.names = this.matches = app.bench.morphs();
    this.size = app.bench.settings.sliderPageSize || this.names.length;
    this.rows = new Map();
    const range = app.bench.settings.sliderRange;
    const empty = app.bench.is_open() ? T.noMorphFile : T.noMesh;
    this.list = el("div");
    this.search = el("input", {type:"search", placeholder:T.morphSearch, "aria-label":T.morphSearch,
      "aria-controls":"morph-list", on:{input:() => this.filter()}});
    this.list.id = "morph-list";
    this.count = el("span", {class:"muted", role:"status", "aria-atomic":"true"});
    const move = (text, label, step) => el("button", {type:"button", text, title:label, "aria-label":label,
      "aria-controls":"morph-list", on:{click:() => this.page(this.start + step)}});
    this.prev = move("‹", T.morphPrevious, -this.size);
    this.next = move("›", T.morphNext, this.size);
    this.tools = el("div", {class:"row morph-tools", on:{keydown:e => this.navigate(e)}},
                    [this.search, this.prev, this.count, this.next]);
    this.section = el("section", {"data-mode":"morphs", "data-tab":"sliders"}, [
      el("h2", {text:T.secSliders}),
      app.bench.server ? el("button", {class:"fs-entry", type:"button", text:T.fsLaunch, on:{click:()=>{
        this.studio ??= new FieldStudio(app);
        this.studio.show();
      }}}) : null,
      this.names.length ? this.tools : el("div", {class:"muted", text:empty}),
      this.list,
      el("div", {class:"row", style:"margin-top:6px"}, [
        el("button", {text:T.btnResetSliders, on:{click:() => app.invoke("reset_sliders")}}),
        el("span", {class:"muted", text:T.sliderRange + range[0] + " … " + range[1] + T.fromSettings})])]);
    if (this.names.length) this.page(0);
  }
  filter() {
    this.matches = filterLabels(this.names, this.search.value, name => name);
    this.page(0);
  }
  navigate(event) {
    if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "PageDown") this.next.click();
    else if (event.key === "PageUp") this.prev.click();
    else if (event.target === this.search && event.key === "Enter") this.rows.values().next().value?.num.focus();
    else if (event.target === this.search && event.key === "Escape") {
      this.search.value = "";
      this.filter();
    } else return;
    event.preventDefault();
  }
  page(start) {
    this.start = start;
    const total = this.matches.length, end = Math.min(total, start + this.size);
    const active = document.activeElement;
    this.prev.hidden = this.next.hidden = total <= this.size;
    this.prev.disabled = start === 0;
    this.next.disabled = end === total;
    this.count.textContent = total ? (start + 1) + "–" + end + " / " + total : "0 / " + this.names.length;
    this.count.setAttribute("aria-label", total ? say(T.morphPages, {first:start+1, last:end, total}) : T.morphEmpty);
    this.rows.clear();
    this.list.textContent = "";
    for (const name of this.matches.slice(start, end)) this.addRow(name);
    if (!total) this.list.appendChild(el("div", {class:"muted morph-empty", text:T.morphEmpty}));
    this.refresh(this.app.bench.sliders());
    if (!this.prev.hidden && (active === this.next || active === this.prev) && active.disabled)
      (active === this.next ? this.prev : this.next).focus();
    // A sticky search bar can still be visible several screens into the previous page.
    if (this.section.parentElement && this.section.getBoundingClientRect().top < this.section.parentElement.getBoundingClientRect().top)
      this.section.scrollIntoView({block:"start"});
  }
  addRow(name) {
    const {sliderStep:step, sliderRange:[min, max]} = this.app.bench.settings;
    const rng = el("input", {type:"range", min, max, step, "aria-label":name});
    const num = el("input", {type:"number", step, "aria-label":name});
    const sync = () => {
      const values = this.app.bench.sliders();
      const value = Object.hasOwn(values, name) ? values[name] : 0;
      rng.value = value;
      num.value = fmt(value);
    };
    const set = value => { if (this.app.invoke("set_slider", name, value) === undefined) sync(); };
    rng.addEventListener("input", () => { num.value = rng.value; set(Number(rng.value)); });
    num.addEventListener("change", () => set(num.validity.badInput ? NaN : Number(num.value)));
    num.addEventListener("blur", sync);
    const row = el("div", {class:"slider"}, [el("span", {class:"name", text:name, title:name}), rng, num]);
    this.rows.set(name, {row, rng, num});
    this.list.appendChild(row);
  }
  refresh(values) {
    for (const [name, {row, rng, num}] of this.rows) {
      const active = Object.hasOwn(values, name), value = active ? values[name] : 0;
      if (document.activeElement !== rng) rng.value = value;
      if (document.activeElement !== num) num.value = fmt(value);
      row.classList.toggle("active", active);
    }
  }
}

// ---- side panel ----------------------------------------------------------------------------
