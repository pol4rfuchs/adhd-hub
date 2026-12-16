import { $, state, preferences, setMsg } from "./state.js";
import { api } from "./api.js";
import { chooseThread } from "./now.js";
import { copyText } from "./dom.js";
import { loadOverview } from "./load.js";

const panel = $("support");
const form = $("plan-form");
const route = id => "/support/" + encodeURIComponent(id);
const post = data => ({method:"POST", body:JSON.stringify(data)});
const report = error => setMsg(error.message);
const status = text => { $("plan-status").textContent = text; };
let selected, generation = 0, search = 0;

document.addEventListener("keydown", event => {
  if (!$("match-section").hidden && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k"
      && !$("app-shell").hidden && !document.querySelector("dialog[open]")) {
    event.preventDefault();
    $("btn-capture").click();
  }
});

async function list() {
  const request = ++search;
  const query = new URLSearchParams();
  if ($("capacity").value) query.set("energy", $("capacity").value);
  if ($("budget").value) query.set("minutes", $("budget").value);
  const items = await api("/support/choices?" + query);
  if (request !== search) return;
  $("options").replaceChildren();
  if (!items.length) $("options").textContent = "No matches. Try a wider budget.";
  for (const item of items) {
    const button = document.createElement("button");
    button.textContent = [item.summary, item.project, item.energy, item.minutes && item.minutes + " min", item.blocked && "blocked"].filter(Boolean).join(" · ");
    button.onclick = () => chooseThread(item.id);
    $("options").append(button);
  }
}

async function current(force = false) {
  const id = state.chosenId;
  if (!panel.open || (!force && selected === id)) return;
  const request = ++generation;
  selected = null;
  $("plan").hidden = true;
  $("step-list").replaceChildren();
  $("split-source").textContent = $("drift-result").textContent = "";
  $("check-goal").reset();
  $("park").hidden = true;
  status("");
  if (!id) return;
  const task = await api(route(id));
  if (request !== generation || state.chosenId !== id) return;
  selected = id;
  $("plan-title").textContent = task.summary;
  for (const field of form.elements) if (field.name) field.value = task[field.name] ?? "";
  $("plan").hidden = false;
}
panel.ontoggle = () => {
  if (panel.open) {
    list().catch(report);
    current(true).catch(report);
  }
};
document.addEventListener("hub-choice", () => current().catch(report));
$("capacity").onchange = $("budget").onchange = () => list().catch(report);
form.onsubmit = async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  data.minutes = Number(data.minutes) || null;
  try {
    await api(route(selected), {method:"PUT", body:JSON.stringify(data)});
    status("Details saved.");
    await list();
  } catch (error) { report(error); }
};
$("handoff").onclick = async () => {
  try { await copyText(JSON.stringify(await api(route(selected)), null, 2), "Handoff copied."); }
  catch (error) { report(error); }
};
async function split(ai) {
  const id = selected;
  $("split-source").textContent = "Preparing steps…";
  const result = await api(route(id) + "/steps?use_ai=" + ai, post({}));
  if (id !== selected) return;
  $("split-source").textContent = result.source === "AI" ? "AI suggestions" : ai ? "AI unavailable. Local suggestions" : "Local suggestions";
  $("step-list").replaceChildren();
  for (const step of result.steps) {
    const li = document.createElement("li");
    li.textContent = step;
    $("step-list").append(li);
  }
}
$("split").onclick = () => split(false).catch(report);
$("split-ai").onclick = () => split(true).catch(report);
const activity = $("check-goal").querySelector("input");
$("check-goal").onsubmit = async event => {
  event.preventDefault();
  const id = selected;
  try {
    const result = await api(route(id) + "/drift", post({text:activity.value}));
    if (id !== selected) return;
    $("drift-result").textContent = (result.possible_drift ? "Possible detour. " : "No clear detour. ") + "Goal · " + result.goal;
    $("park").hidden = !result.possible_drift;
  } catch (error) { report(error); }
};
$("park").onclick = () => {
  $("btn-capture").click();
  $("capture-summary").value = activity.value;
};
async function wins() {
  const zone = state.overviewCache?.insights?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const rows = await api("/support/today?timezone=" + encodeURIComponent(zone));
  $("win-list").replaceChildren();
  for (const row of rows) {
    const li = document.createElement("li");
    li.textContent = row.summary;
    $("win-list").append(li);
  }
  if (!rows.length) $("win-list").textContent = "No completions recorded today.";
}
$("wins").ontoggle = () => { if ($("wins").open) wins().catch(report); };
$("win-form").onsubmit = async event => {
  event.preventDefault();
  const field = $("win-form").querySelector("input");
  const button = $("win-form").querySelector("button");
  button.disabled = true;
  try {
    await api("/support/capture", post({text:field.value,done:true}));
    field.value = "";
    await Promise.all([wins(),loadOverview()]);
  } catch (error) { report(error); }
  finally { button.disabled = false; }
};

const guard = $("guard");
guard.value = preferences.getItem("support-break-minutes") || "0";
let started, workingOn;
guard.onchange = () => {
  preferences.setItem("support-break-minutes", guard.value);
  started = null;
  $("break-note").hidden = true;
};
setInterval(() => {
  const note = $("break-note");
  if (panel.hidden || !state.focusModeOn || state.focusState !== "working" || !Number(guard.value) || workingOn !== state.chosenId) {
    workingOn = state.chosenId;
    started = null;
    note.hidden = true;
    return;
  }
  started ??= Date.now();
  if (Date.now() - started < Number(guard.value) * 60000) return;
  note.textContent = "Time for a stretch? Your goal · " + (state.chosenThread?.goal || state.chosenThread?.summary || "");
  const later = document.createElement("button");
  later.textContent = "Remind me later";
  later.onclick = () => { started = Date.now(); note.hidden = true; };
  note.append(" ", later);
  note.hidden = false;
  started = Date.now();
}, 5000);

for (const toggle of document.querySelectorAll("[data-support-control]")) {
  const section = $(toggle.dataset.supportControl);
  const key = "hub-show-" + section.id;
  const apply = () => {
    section.hidden = !toggle.checked;
    if (section.hidden) {
      section.open = false;
      if (section.id === "match-section") $("capture-auto").checked = false;
    }
  };
  toggle.checked = preferences.getItem(key) !== "false";
  apply();
  toggle.onchange = () => {
    preferences.setItem(key, String(toggle.checked));
    apply();
  };
}
