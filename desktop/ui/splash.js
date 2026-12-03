import { deriveScreen, diagnosticSourceForState } from "./screen-state.mjs";

// ---- bridge: Tauri when available, scripted demo otherwise ------------
(function () {
  const tauri = window.__TAURI__;
  if (tauri) {
    const invoke = (cmd, args) => tauri.core.invoke(cmd, args);
    window.lemmaDesktop = {
      start: () => invoke("start"),
      stop: (includeInfra = false) => invoke("stop", { includeInfra }),
      restart: () => invoke("restart"),
      prepareRuntime: () => invoke("prepare_runtime"),
      openApp: () => invoke("open_app"),
      openAuth: (mode = "signin") => invoke("login", { mode }),
      openLogs: () => invoke("open_logs"),
      diagnosticLogs: (source, cursor = null) =>
        invoke("diagnostic_logs", { source, cursor }),
      chooseConnectionMode: () => invoke("choose_connection_mode"),
      // `server` only when the person typed one: Lemma Cloud's call is unchanged.
      setConnectionMode: (mode, server = null) =>
        invoke("set_connection_mode", server ? { mode, server } : { mode }),
      getState: () => invoke("get_state"),
      // What the download page asked, kept until the way in takes it.
      rememberFirstRun: (answers) => invoke("remember_first_run", { answers }),
      // While a question is on screen the shell does not open the workspace
      // over it; this page opens it when the person is done.
      holdFirstRunOpen: (holding) => invoke("hold_first_run_open", { holding }),
      recoveryOptions: () => invoke("local_recovery_options"),
      openRecovery: () => invoke("open_control_center", { page: "recovery" }),
      openControlPage: (page) => invoke("open_control_center", { page }),
      resetLocalData: () => invoke("reset_local_data"),
      resetFullReinstall: () => invoke("reset_full_reinstall"),
      onLog: (cb) => { tauri.event.listen("lemma:log", (e) => cb(e.payload)); },
      onState: (cb) => { tauri.event.listen("lemma:state", (e) => cb(e.payload)); },
    };
    return;
  }
  const listeners = { log: [], state: [] };
  const seq = ["download", "check", "infra", "workspace", "migrations", "backend", "frontend", "verify", "ready"];
  let i = 0, timer = null;
  const push = (s) => listeners.state.forEach((cb) => cb(s));
  const step = () => {
    const key = seq[i];
    push({
      status: key, phase: key, phaseKey: key,
      progress: Math.round(((i + 1) / seq.length) * 100),
      etaSeconds: (seq.length - i) * 7, setup: true,
      downloadedBytes: key === "download" ? 104857600 : null,
      totalBytes: key === "download" ? 524288000 : null,
      error: false, ready: key === "ready", running: true,
      mode: "local", url: "", apiUrl: "",
    });
    listeners.log.forEach((cb) => cb(`[demo] phase: ${key}`));
    if (i < seq.length - 1) { i += 1; timer = setTimeout(step, 7000); }
  };
  window.lemmaDesktop = {
    start: () => { clearTimeout(timer); i = 0; step(); },
    stop: () => clearTimeout(timer),
    restart: () => { clearTimeout(timer); i = 0; step(); },
    prepareRuntime: () => console.log("[demo] prepare Windows runtime"),
    openApp: () => console.log("[demo] open app"),
    openAuth: (mode = "signin") => console.log("[demo] open auth", mode),
    openLogs: () => console.log("[demo] open logs"),
    diagnosticLogs: (source) => Promise.resolve({
      source: source || "events",
      entries: `[demo] ${source || "events"} log is available here`,
      nextCursor: "v1:demo:1",
      sources: [
        { id: "events", label: "Events" },
        { id: "backend", label: "Backend" },
        { id: "frontend", label: "Frontend" },
      ],
    }),
    chooseConnectionMode: () => console.log("[demo] switch mode"),
    setConnectionMode: (mode) => { console.log("[demo] mode:", mode); if (mode === "local") window.lemmaDesktop.start(); },
    getState: () => Promise.resolve({ status: "waiting", phaseKey: "boot", progress: 2, ready: false, running: false, error: false, setup: true, mode: "undecided" }),
    rememberFirstRun: (answers) => { console.log("[demo] first-run answers", answers); return Promise.resolve(); },
    holdFirstRunOpen: (holding) => { console.log("[demo] hold the open", holding); return Promise.resolve(); },
    recoveryOptions: () => Promise.resolve({
      dataResetAvailable: true,
      fullReinstallAvailable: true,
      installedRuntimeRelease: "0.0.0-demo",
      dataDiskAllocatedBytes: 0,
    }),
    resetLocalData: () => console.log("[demo] reset local data"),
    resetFullReinstall: () => console.log("[demo] full reinstall"),
    onLog: (cb) => listeners.log.push(cb),
    onState: (cb) => listeners.state.push(cb),
  };
})();

// ---- the script: poetic line + honest mono subtitle per real phase ----
const IS_WINDOWS = /Windows/i.test(navigator.userAgent);
document.getElementById("local-network-permission").hidden = IS_WINDOWS;
const DEVICE = IS_WINDOWS ? "PC" : "Mac";
/** Any sentence about the machine, said the way this machine's owner would. */
function forThisDevice(text) {
  if (!IS_WINDOWS) return text;
  return text.replace(/\bthis Mac\b/g, "this PC").replace(/\bthis mac\b/g, "this PC");
}
const VOICE = {
  boot:       [`A new kind of workspace is arriving on this ${DEVICE}.`, "starting"],
  download:   ["Bringing the runtime here.", "downloading runtime"],
  check:      ["Preparing the ground.", "toolchain & configuration"],
  infra:      ["Giving it memory.", "database & cache"],
  workspace:  ["Building a safe room for agents to work in.", "agent sandbox"],
  migrations: ["Laying down structure.", "schemas & migrations"],
  backend:    ["Waking the services.", "core services"],
  frontend:   ["Drawing the interface.", "app"],
  verify:     ["Final checks.", "verifying"],
  ready:      ["It's ready.", "all systems up · your account and data stay on this mac"],
  stopping:   ["Winding down.", "stopping services"],
  stopped:    ["Asleep.", "services stopped"],
};
const READY_LINE = "It's ready. Opening Lemma.";
const openIntent = new URLSearchParams(location.search).get("intent");
// This window was opened to watch something stop. The daemon can still emit
// a snapshot taken before the stop began, and acting on its `ready` would
// navigate the user into a workspace whose services are going away.
const isShuttingDown = openIntent === "quit" || openIntent === "stop";

const scene = document.getElementById("scene");
const lineEl = document.getElementById("line");
const truth = document.getElementById("truth");
const whisper = document.getElementById("whisper");
const progressEl = document.querySelector(".progress");
const bar = document.getElementById("bar");
const runinfo = document.getElementById("runinfo");
const openBtn = document.getElementById("open-app");
const errwrap = document.getElementById("errwrap");
const errdetail = document.getElementById("errdetail");
const retryBtn = document.getElementById("retry");
const prepareWindowsBtn = document.getElementById("prepare-windows");
const resetDataBtn = document.getElementById("reset-data");
const fullReinstallBtn = document.getElementById("full-reinstall");
const keepDataLink = document.getElementById("keep-data");
const errorRecoveryBtn = document.getElementById("error-recovery");
const errnote = document.getElementById("errnote");
const cloudSetupError = document.getElementById("cloud-setup-error");
// What the reset button is called on the screen showing it, so the label it
// goes back to after a reset attempt is that screen's, not a hard-coded one.
let resetLabel = "Reset local data";
const operationStatus = document.getElementById("operation-status");
const operationDetail = document.getElementById("operation-detail");
const operationMeta = document.getElementById("operation-meta");

// "this Mac" is never right on Windows, so text nodes are rewritten wholesale
// rather than by a list of ids someone has to remember to extend. Attributes
// and element structure are untouched.
function speakTheRightDevice(root) {
  if (!IS_WINDOWS) return;
  // SCRIPT and STYLE hold text nodes too. Rewriting them changes nothing
  // anyone sees, but leaves a DOM whose source no longer matches the file.
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) =>
      node.parentNode && /^(SCRIPT|STYLE)$/.test(node.parentNode.nodeName)
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT,
  });
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const spoken = forThisDevice(node.nodeValue);
    if (spoken !== node.nodeValue) node.nodeValue = spoken;
  }
}
speakTheRightDevice(document.body);
// The lines written from JS never passed through that walk, so the phase
// subtitles kept saying "mac" on a PC. Rewritten once here rather than at
// every `say()`, so the table stays readable as prose.
for (const key of Object.keys(VOICE)) VOICE[key] = VOICE[key].map(forThisDevice);

let shownLine = "";
let queuedLine = null;
let saying = false;
function say(rawText) {
  const text = forThisDevice(rawText);
  if (saying) { queuedLine = text; return; }
  if (text === shownLine) return;
  saying = true;
  lineEl.classList.add("out");
  setTimeout(() => {
    lineEl.textContent = text;
    shownLine = text;
    lineEl.classList.remove("out");
    lineEl.classList.add("pre");
    void lineEl.offsetHeight;
    lineEl.classList.remove("pre");
    setTimeout(() => {
      saying = false;
      if (queuedLine !== null) {
        const next = queuedLine;
        queuedLine = null;
        say(next);
      }
    }, 900);
  }, 440);
}

let sawSetup = false;
let lastPhase = "";
let lastState = null;
/* The mode this page loaded in, for before any state has been drawn. */
let bootMode;
let readyOpenTimer = null;
let startRequestPending = false;
function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = value >= 100 || unit === 0 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toFixed(digits)} ${units[unit]}`;
}
function operationSummary(s) {
  const parts = [];
  if (Number.isFinite(s.progress)) parts.push(`${Math.min(100, Math.max(0, s.progress))}%`);
  if (Number.isFinite(s.downloadedBytes) && Number.isFinite(s.totalBytes) && s.totalBytes > 0) {
    parts.push(`${formatBytes(s.downloadedBytes)} of ${formatBytes(s.totalBytes)}`);
  }
  if (Number.isFinite(s.throughputBytesPerSecond) && s.throughputBytesPerSecond > 0) {
    parts.push(`${formatBytes(s.throughputBytesPerSecond)}/s`);
  }
  if (s.etaSeconds) parts.push(`about ${formatEta(s.etaSeconds)} remaining`);
  return parts.join(" · ");
}
function operationDescription(s, fallback) {
  const status = String(s.status || "").trim();
  const phase = String(s.phase || "").trim();
  if (!status || status === phase) return fallback;
  const prefix = `${phase}: `;
  return status.startsWith(prefix) ? status.slice(prefix.length) : status;
}
function hideOperationStatus() {
  operationStatus.hidden = true;
  operationDetail.textContent = "";
  operationMeta.textContent = "";
}
function showOperationStatus(title, detail, meta) {
  say(title);
  operationDetail.textContent = detail;
  operationMeta.textContent = meta;
  operationStatus.hidden = false;
}
function clearPrimaryBusy() {
  startRequestPending = false;
  openBtn.disabled = false;
  openBtn.classList.remove("busy");
  openBtn.removeAttribute("aria-busy");
}
function scheduleReadyOpen() {
  if (isShuttingDown) return;
  // Somebody mid-answer is not taken away from it: the open waits for them.
  if (waitingOnAnswers()) { readyWhileAsking = true; return; }
  clearTimeout(readyOpenTimer);
  readyOpenTimer = setTimeout(async () => {
    if (!lastState?.ready || lastState.error) return;
    try {
      if (!(await readyToOpen())) return;
      await window.lemmaDesktop.openApp();
    } catch (error) {
      giveQuestionsBack();
      clearPrimaryBusy();
      openBtn.hidden = false;
      openBtn.textContent = "Open Lemma";
      appendLog(`ERROR ${String(error)}`);
    }
  }, 650);
}
/* Startup warnings, in the same words Local settings uses for them. The
 * sentence is the daemon's, which knows the versions involved; this adds a
 * title and the one place to go next. */
const STARTUP_WARNINGS = {
  "update-interrupted": { title: "Your last update didn't finish", action: "Check for updates", page: "updates" },
  "update-record-unreadable": { title: "Lemma couldn't read an update in progress", action: "Check for updates", page: "updates" },
  "settings-writes-disabled": { title: "Settings changes are turned off", action: "Open diagnostics", page: "diagnostics" },
};
const REPAIRED_ON_START = { title: "Lemma repaired something while starting", action: "Open diagnostics", page: "diagnostics" };
const startupWarningsEl = document.getElementById("startup-warnings");
function renderStartupWarnings(warnings) {
  const list = Array.isArray(warnings) ? warnings.filter((w) => w && typeof w.message === "string" && w.message.trim()) : [];
  startupWarningsEl.hidden = list.length === 0;
  startupWarningsEl.replaceChildren(...list.map((warning) => {
    const copy = STARTUP_WARNINGS[warning.code] || REPAIRED_ON_START;
    const box = document.createElement("div");
    box.className = "startup-warning";
    box.dataset.warningCode = String(warning.code || "");
    const title = document.createElement("strong");
    title.textContent = copy.title;
    const message = document.createElement("p");
    message.textContent = warning.message;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = copy.action;
    button.addEventListener("click", () => {
      Promise.resolve(window.lemmaDesktop.openControlPage?.(copy.page)).catch((error) => appendLog(`ERROR ${String(error)}`));
    });
    box.append(title, message, button);
    return box;
  }));
}

/* What Lemma is doing, in a word, under its bars on the left -- as the
   workspace's way in says "Listening" or "Working". */
const runStatus = document.getElementById("run-status");
function runStatusWord(state, screen) {
  if (isShuttingDown || screen.phaseKey === "stopping") return "Stopping";
  if (screen.screen === "error" || state.error) return "Needs you";
  if (state.ready) return "Ready";
  return screen.sawSetup ? "Setting up" : "Starting";
}

function renderState(s) {
  if (!s) return;
  renderStartupWarnings(s.warnings);
  syncAskingWith(s);
  if (openIntent === "quit") {
    clearTimeout(readyOpenTimer);
    stopWhispers();
    hideConnectionChoice();
    switchModeBtn.hidden = true;
    openBtn.hidden = true;
    prepareWindowsBtn.hidden = true;
    showRecoveryButtons(false, false);
    say(s.error ? "Lemma could not finish stopping." : "Stopping Lemma.");
    truth.textContent = s.phaseKey === "stopping" ? s.status : "Waiting for local work to stop safely";
    errwrap.hidden = !s.error;
    errdetail.textContent = s.error ? s.status : "";
    retryBtn.textContent = "Retry shutdown";
    retryBtn.hidden = !s.error;
    progressEl.classList.toggle("active", !s.error);
    return;
  }
  // `deriveScreen` may not decline a state. This function is the only thing
  // that draws the screen and the only thing that schedules the move to the
  // workspace, so a state nothing handles leaves the bare static logo up for
  // good -- which is exactly what a stuck first run looked like. A state with
  // no phase is still a state, and `lastPhase` is how it keeps one.
  const screen = deriveScreen(s, { lastPhase, sawSetup, isShuttingDown, windows: IS_WINDOWS });

  if (screen.screen === "choosing") {
    showChooser();
    return;
  }
  lastState = s;
  switchModeBtn.hidden = s.mode !== "local";
  if (s.running || s.ready) hideConnectionChoice();
  sawSetup = screen.sawSetup;
  lastPhase = screen.phaseKey;
  runStatus.textContent = runStatusWord(s, screen);

  if (screen.screen === "error") {
    if (logPanel.hidden) activeLogSource = screen.logSource;
    clearTimeout(readyOpenTimer);
    clearPrimaryBusy();
    hideOperationStatus();
    progressEl.classList.remove("active");
    window.__orb?.stall();
    scene.classList.add("stalled");
    scene.classList.remove("awake");
    say(screen.headline);
    truth.textContent = screen.windowsSetup
      ? "one-time Windows setup · no Docker Desktop or Ubuntu"
      : screen.windowsRestart
        ? "restart Windows, then reopen Lemma"
        : "";
    errdetail.textContent = screen.errorDetail;
    errnote.textContent = screen.note;
    errnote.hidden = !screen.note;
    errwrap.hidden = false;
    keepDataLink.hidden = !screen.keepDataUrl;
    if (screen.keepDataUrl) keepDataLink.href = screen.keepDataUrl;
    errorRecoveryBtn.hidden = !screen.showRecovery;
    resetLabel = screen.resetLabel;
    if (!resetDataBtn.disabled) resetDataBtn.textContent = resetLabel;
    // Keeping the data is the filled button when it is offered; erasing it
    // steps down to an outlined one in the error colour.
    resetDataBtn.classList.toggle("danger", Boolean(screen.keepDataUrl));
    prepareWindowsBtn.hidden = !screen.showPrepareWindows;
    prepareWindowsBtn.disabled = false;
    prepareWindowsBtn.textContent = "Set up Windows runtime";
    showRecoveryButtons(screen.showResetData, screen.showFullReinstall && !screen.keepDataUrl);
    retryBtn.hidden = !screen.showRetry;
    openBtn.hidden = true;
    whisper.classList.remove("on");
    return;
  }
  if (scene.classList.contains("stalled")) window.__orb?.resume();
  scene.classList.remove("stalled");
  errwrap.hidden = true;
  errnote.hidden = true;
  keepDataLink.hidden = true;
  errorRecoveryBtn.hidden = true;
  prepareWindowsBtn.hidden = true;
  retryBtn.hidden = false;
  showRecoveryButtons(false, false);

  const voice = VOICE[screen.phaseKey] || VOICE.boot;
  if (screen.screen === "stopping") {
    clearPrimaryBusy();
    say(VOICE.stopping[0]);
    truth.textContent = VOICE.stopping[1];
    openBtn.hidden = true;
    whisper.classList.remove("on");
    stopWhispers();
    progressEl.classList.add("active");
    bar.style.width = "100%";
    return;
  }
  if (screen.screen === "ready") {
    clearPrimaryBusy();
    hideOperationStatus();
    window.__orb?.awake();
    scene.classList.add("awake");
    say(READY_LINE);
    truth.textContent = VOICE.ready[1];
    primaryAction = screen.primaryAction;
    openBtn.textContent = "Open Lemma";
    openBtn.hidden = !screen.showOpen;
    whisper.classList.remove("on");
    stopWhispers();
    scheduleReadyOpen();
  } else if (screen.screen === "stopped") {
    clearTimeout(readyOpenTimer);
    clearPrimaryBusy();
    hideOperationStatus();
    window.__orb?.resume();
    scene.classList.add("awake");
    say(VOICE.stopped[0]);
    truth.textContent = VOICE.stopped[1];
    primaryAction = screen.primaryAction;
    openBtn.textContent = "Start Lemma";
    openBtn.hidden = !screen.showOpen;
    whisper.classList.remove("on");
  } else {
    if (scene.classList.contains("awake")) {
      scene.classList.remove("awake");
      window.__orb?.resume();
      startWhispers();
    }
    openBtn.hidden = true;
    openBtn.disabled = true;
    openBtn.classList.remove("busy");
    const title = String(s.phase || "").trim() || voice[0];
    showOperationStatus(
      title,
      operationDescription(s, voice[1]),
      operationSummary(s),
    );
    truth.textContent = s.setup
      ? "first setup in progress · keep lemma open"
      : "local services are starting";
  }

  bar.style.width = `${screen.progressWidth}%`;
  progressEl.classList.toggle("active", screen.progressActive);
  runinfo.textContent = screen.runInfo;
}
function formatEta(seconds) {
  return seconds >= 90 ? `${Math.round(seconds / 60)}m` : `${seconds}s`;
}

// ---- whispers: one quiet concept at a time -----------------------------
let whispers = [];
let whisperIndex = 0;
let whisperTimer = null;
function nextWhisper() {
  if (scene.classList.contains("choosing")) return;
  if (!whispers.length) return;
  whisper.classList.remove("on");
  setTimeout(() => {
    const c = whispers[whisperIndex % whispers.length];
    whisperIndex += 1;
    whisper.innerHTML = "";
    const term = document.createElement("span");
    term.className = "term";
    term.textContent = c.term;
    whisper.appendChild(term);
    whisper.appendChild(document.createTextNode(" — " + lowerFirst(c.oneLiner)));
    whisper.classList.add("on");
  }, 1400);
}
function lowerFirst(text) { return text.charAt(0).toLowerCase() + text.slice(1); }
function startWhispers() {
  clearInterval(whisperTimer);
  nextWhisper();
  whisperTimer = setInterval(nextWhisper, 14000);
}
function stopWhispers() { clearInterval(whisperTimer); }

fetch("concepts.gen.json")
  .then((r) => r.json())
  .then((data) => {
    whispers = data.tour || [];
    setTimeout(startWhispers, 5000);
  })
  .catch(() => {});

// ---- log ----------------------------------------------------------------
const logPanel = document.getElementById("log-panel");
const logEl = document.getElementById("log");
const logTabs = document.getElementById("log-tabs");
const logLines = [];
let activeLogSource = "events";
let diagnosticLog = "";
let diagnosticCursor = null;
let logRefreshTimer = null;
function renderLog() {
  const live = activeLogSource === "events" ? logLines.join("\n") : "";
  const sections = [diagnosticLog, live].filter(Boolean);
  logEl.textContent = sections.join("\n");
  logEl.scrollTop = logEl.scrollHeight;
}
// A `role="tablist"` whose children are plain buttons is worse than no role
// at all: it announces a tab list and then nothing inside it is a tab, the
// selected one is distinguishable only by colour, and arrow keys do nothing.
function renderLogTabs(sources) {
  // Choosing a source re-reads the log, which re-renders these buttons and
  // destroys the one that was focused -- dropping keyboard focus to the
  // document. Arrow-keying through the sources would move focus once and
  // then lose it.
  const hadFocus = logTabs.contains(document.activeElement);
  logTabs.innerHTML = "";
  for (const source of sources || []) {
    const button = document.createElement("button");
    button.type = "button";
    button.id = `log-tab-${source.id}`;
    button.setAttribute("role", "tab");
    button.setAttribute("aria-controls", "log");
    const selected = source.id === activeLogSource;
    button.setAttribute("aria-selected", String(selected));
    // One stop for the whole set, as the tabs pattern requires: Tab reaches
    // the list, then Left/Right move within it.
    button.tabIndex = selected ? 0 : -1;
    button.textContent = source.label;
    button.classList.toggle("active", selected);
    button.addEventListener("click", () => selectLogSource(source.id));
    logTabs.appendChild(button);
    if (selected) {
      logEl.setAttribute("aria-labelledby", button.id);
      if (hadFocus) button.focus();
    }
  }
}

logTabs.addEventListener("keydown", (event) => {
  const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  if (!step) return;
  const tabs = [...logTabs.querySelectorAll('[role="tab"]')];
  const current = tabs.indexOf(document.activeElement);
  if (current < 0) return;
  event.preventDefault();
  const next = tabs[(current + step + tabs.length) % tabs.length];
  next.focus();
  next.click();
});
async function refreshDiagnosticLog({ append = false } = {}) {
  try {
    const snapshot = await window.lemmaDesktop.diagnosticLogs(
      activeLogSource,
      append ? diagnosticCursor : null,
    );
    if (append && snapshot.entries && !snapshot.entries.startsWith("No ")) {
      diagnosticLog += snapshot.entries;
    } else if (!append) {
      diagnosticLog = snapshot.entries || "";
    }
    diagnosticCursor = snapshot.nextCursor;
    renderLogTabs(snapshot.sources);
  } catch (error) {
    diagnosticLog = `Could not read ${activeLogSource} log: ${String(error)}`;
  }
  if (!logPanel.hidden) renderLog();
}
async function selectLogSource(source) {
  activeLogSource = source;
  diagnosticCursor = null;
  diagnosticLog = "";
  await refreshDiagnosticLog();
}
function startLogRefresh() {
  clearInterval(logRefreshTimer);
  logRefreshTimer = setInterval(() => {
    if (!logPanel.hidden) refreshDiagnosticLog({ append: true });
  }, 1000);
}
function stopLogRefresh() {
  clearInterval(logRefreshTimer);
  logRefreshTimer = null;
}
function appendLog(line) {
  if (!line) return;
  logLines.push(line);
  if (logLines.length > 500) logLines.shift();
  if (!logPanel.hidden) renderLog();
}
function toggleLog() {
  logPanel.hidden = !logPanel.hidden;
  scene.classList.toggle("log-open", !logPanel.hidden);
  document.getElementById("toggle-log").textContent = logPanel.hidden ? "log" : "close log";
  if (!logPanel.hidden) {
    refreshDiagnosticLog();
    startLogRefresh();
  } else {
    stopLogRefresh();
  }
}
document.getElementById("toggle-log").addEventListener("click", toggleLog);
document.getElementById("error-logs").addEventListener("click", () => {
  activeLogSource = diagnosticSourceForState(lastState);
  diagnosticCursor = null;
  diagnosticLog = "";
  toggleLog();
});
document.getElementById("close-log").addEventListener("click", toggleLog);
document.getElementById("open-log-folder").addEventListener("click", () =>
  window.lemmaDesktop.openLogs().catch((error) => appendLog(`ERROR ${String(error)}`))
);
document.getElementById("copy-log").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(logEl.textContent || "");
  } catch (error) {
    appendLog(`ERROR Could not copy log: ${String(error)}`);
  }
});

// ---- actions ------------------------------------------------------------
let primaryAction = "open";
async function requestStart() {
  if (startRequestPending) return;
  startRequestPending = true;
  clearTimeout(readyOpenTimer);
  openBtn.disabled = true;
  openBtn.classList.add("busy");
  openBtn.setAttribute("aria-busy", "true");
  openBtn.textContent = "Starting Lemma";
  openBtn.hidden = true;
  showOperationStatus("Starting Lemma.", "Preparing local services", "6%");
  truth.textContent = "request accepted · keep lemma open";
  progressEl.classList.add("active");
  const currentProgress = Number.parseFloat(bar.style.width) || 0;
  bar.style.width = `${Math.max(6, currentProgress)}%`;
  try {
    await window.lemmaDesktop.start();
  } catch (error) {
    clearPrimaryBusy();
    hideOperationStatus();
    openBtn.hidden = false;
    openBtn.textContent = "Try Start again";
    appendLog(`ERROR ${String(error)}`);
  }
}
openBtn.addEventListener("click", async () => {
  if (primaryAction === "start") {
    await requestStart();
    return;
  }
  openBtn.disabled = true;
  openBtn.textContent = "Opening Lemma…";
  errwrap.hidden = true;
  try {
    // By hand as by itself.
    if (!(await readyToOpen())) {
      // Not up any more: the button goes back to what the state says it is.
      openBtn.disabled = false;
      if (lastState) renderState(lastState);
      return;
    }
    await window.lemmaDesktop.openApp();
  } catch (error) {
    giveQuestionsBack();
    openBtn.disabled = false;
    openBtn.textContent = "Try opening Lemma again";
    say("Lemma did not open.");
    truth.textContent = "";
    errdetail.textContent = String(error || "Could not open Lemma.");
    // The services are up; it is the window that failed. The box's Try again
    // starts the stack, which is the wrong retry here -- and the button above
    // already says what the right one is, so the box keeps only the log.
    retryBtn.hidden = true;
    errnote.hidden = true;
    keepDataLink.hidden = true;
    errorRecoveryBtn.hidden = true;
    prepareWindowsBtn.hidden = true;
    showRecoveryButtons(false, false);
    errwrap.hidden = false;
  }
});
retryBtn.addEventListener("click", async () => {
  if (openIntent === "quit") {
    retryBtn.disabled = true;
    try {
      await window.lemmaDesktop.stop(true);
    } catch (error) {
      errdetail.textContent = String(error);
    } finally {
      retryBtn.disabled = false;
    }
    return;
  }
  errwrap.hidden = true;
  scene.classList.remove("stalled");
  say(VOICE.boot[0]);
  startWhispers();
  await requestStart();
});

/* --------------------------------------------------------- recovery ---
 * Shown only when the app has something to offer. `recoveryOptions` says
 * whether there is anything left on this Mac to reset, so a fresh install
 * that failed for some unrelated reason is not told to erase data it does
 * not have.
 *
 * Both buttons confirm natively, inside the command -- WKWebView's own
 * `window.confirm()` silently returns false, so a page-level dialog here
 * would read as "cancelled" every time.
 */
let recoveryOffered = false;
document.getElementById("open-recovery").addEventListener("click", () => {
  window.lemmaDesktop.openRecovery?.().catch((error) => {
    errdetail.textContent = String(error);
    // The box this writes into is hidden unless a failing state put it on
    // screen, and a Local settings window that will not open is not a
    // failing state. So the reason was written somewhere nobody could read.
    errwrap.hidden = false;
  });
});
async function showRecoveryButtons(offer, dataIsUnreadable) {
  if (!offer) {
    resetDataBtn.hidden = true;
    fullReinstallBtn.hidden = true;
    recoveryOffered = false;
    return;
  }
  if (recoveryOffered) return;
  recoveryOffered = true;
  let options = null;
  try {
    options = await window.lemmaDesktop.recoveryOptions();
  } catch {
    // Asking failed, so offer the tier that needs least to work.
    resetDataBtn.hidden = true;
    fullReinstallBtn.hidden = false;
    return;
  }
  resetDataBtn.hidden = !options.dataResetAvailable;
  fullReinstallBtn.hidden = !options.fullReinstallAvailable;
  // Resetting data is the recommended move for data this release cannot
  // read; starting over is always the last resort and never the primary.
  resetDataBtn.classList.toggle("dark", dataIsUnreadable && !resetDataBtn.classList.contains("danger"));
}
errorRecoveryBtn.addEventListener("click", () => {
  window.lemmaDesktop.openRecovery?.().catch((error) => {
    errdetail.textContent = String(error);
  });
});

resetDataBtn.addEventListener("click", async () => {
  resetDataBtn.disabled = true;
  resetDataBtn.textContent = "Resetting…";
  try {
    await window.lemmaDesktop.resetLocalData();
  } catch (error) {
    errdetail.textContent = String(error);
  } finally {
    resetDataBtn.disabled = false;
    resetDataBtn.textContent = resetLabel;
  }
});

fullReinstallBtn.addEventListener("click", async () => {
  fullReinstallBtn.disabled = true;
  fullReinstallBtn.textContent = "Starting over…";
  try {
    await window.lemmaDesktop.resetFullReinstall();
  } catch (error) {
    errdetail.textContent = String(error);
  } finally {
    fullReinstallBtn.disabled = false;
    fullReinstallBtn.textContent = "Start over";
  }
});
prepareWindowsBtn.addEventListener("click", () => {
  prepareWindowsBtn.disabled = true;
  prepareWindowsBtn.textContent = "Waiting for Windows…";
  errdetail.textContent = "Approve the Windows prompt. Lemma will continue here when setup finishes.";
  window.lemmaDesktop.prepareRuntime().catch((error) => {
    prepareWindowsBtn.disabled = false;
    prepareWindowsBtn.textContent = "Try Windows setup again";
    errdetail.textContent = String(error || "Windows runtime setup could not start.");
  });
});
const switchModeBtn = document.getElementById("switch-mode");
switchModeBtn.addEventListener("click", () => window.lemmaDesktop.chooseConnectionMode());

// ---- first-launch chooser ------------------------------------------------
const chooseEl = document.getElementById("choose");
const localConfirmEl = document.getElementById("local-confirm");
const localSetupError = document.getElementById("local-setup-error");
const confirmLocalBtn = document.getElementById("confirm-local");
function showChooser() {
  const entering = chooseEl.hidden;
  // Back at the choice, the questions belong to a setup that is not
  // happening: neither they nor their hold may outlive it.
  stopAsking();
  scene.classList.remove("choosing");
  scene.classList.add("welcoming");
  chooseEl.hidden = false;
  localConfirmEl.hidden = true;
  switchModeBtn.hidden = true;
  localSetupError.hidden = true;
  confirmLocalBtn.disabled = false;
  confirmLocalBtn.textContent = "Install local services";
  stopWhispers();
  whisper.classList.remove("on");
  hideOperationStatus();
  // The serif line is the welcome. It says nothing about what is installed on
  // this machine, because nothing has looked yet and a wrong guess here tells
  // someone the app is not for them before they have used it.
  say("Welcome to Lemma.");
  truth.textContent = "";
  // Lemma Cloud is the recommended way in, so it is the keyboard's first stop.
  if (entering) document.getElementById("choose-cloud").focus({ preventScroll: true });
}
function showLocalConfirmation() {
  scene.classList.remove("welcoming");
  scene.classList.add("choosing");
  chooseEl.hidden = true;
  localConfirmEl.hidden = false;
  switchModeBtn.hidden = true;
  localSetupError.hidden = true;
  hideOperationStatus();
  say("Set up Lemma on this Mac?");
  truth.textContent = "review before installation";
  // The button that was focused has just been hidden, which drops focus to
  // <body>: a keyboard user lands nowhere and a screen reader announces
  // nothing. `showChooser` already moves focus on the way in; this is the
  // same courtesy on the way forward.
  confirmLocalBtn.focus({ preventScroll: true });
}
function hideConnectionChoice() {
  scene.classList.remove("choosing", "welcoming");
  chooseEl.hidden = true;
  localConfirmEl.hidden = true;
}
document.getElementById("choose-local").addEventListener("click", showLocalConfirmation);
document.getElementById("back-to-choices").addEventListener("click", showChooser);
confirmLocalBtn.addEventListener("click", async () => {
  confirmLocalBtn.disabled = true;
  confirmLocalBtn.textContent = "Starting…";
  hideConnectionChoice();
  showOperationStatus("Preparing local Lemma.", "Starting the private runtime", "2%");
  truth.textContent = "first setup in progress · keep lemma open";
  // Asked now, not after: the call below can take as long as the setup.
  askWhileWaiting({ windowRebuilds: (lastState?.mode ?? bootMode) !== "local" });
  try {
    await window.lemmaDesktop.setConnectionMode("local");
    switchModeBtn.hidden = false;
  } catch (error) {
    stopAsking();
    showLocalConfirmation();
    localSetupError.textContent = String(error || "Local setup could not start.");
    localSetupError.hidden = false;
    confirmLocalBtn.disabled = false;
    confirmLocalBtn.textContent = "Try local setup again";
  }
});
const chooseServerBtn = document.getElementById("choose-server");
const serverForm = document.getElementById("server-form");
const serverInput = document.getElementById("server-url");
const connectServerBtn = document.getElementById("connect-server");
const serverSetupError = document.getElementById("server-setup-error");
chooseServerBtn.addEventListener("click", () => {
  const opening = serverForm.hidden;
  serverForm.hidden = !opening;
  chooseServerBtn.setAttribute("aria-expanded", String(opening));
  if (opening) serverInput.focus({ preventScroll: true });
});
serverForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const server = serverInput.value.trim();
  serverSetupError.hidden = true;
  if (!server) {
    serverSetupError.textContent = "Enter your Lemma server's address.";
    serverSetupError.hidden = false;
    serverInput.focus();
    return;
  }
  connectServerBtn.disabled = true;
  connectServerBtn.textContent = "Checking…";
  try {
    // The shell checks the address answers as a Lemma server before it saves
    // anything, and says why when it does not -- so a typo is said here, on
    // the form, rather than as a blank window.
    await window.lemmaDesktop.setConnectionMode("hosted", server);
    hideConnectionChoice();
    say("Taking you to your Lemma server.");
    truth.textContent = server;
  } catch (error) {
    serverSetupError.textContent = String(error || "Couldn't connect to that server.");
    serverSetupError.hidden = false;
    serverInput.focus();
  } finally {
    connectServerBtn.disabled = false;
    connectServerBtn.textContent = "Connect";
  }
});
document.getElementById("choose-cloud").addEventListener("click", async () => {
  cloudSetupError.hidden = true;
  hideConnectionChoice();
  say("Taking you to Lemma Cloud.");
  truth.textContent = "lemma.work";
  try {
    await window.lemmaDesktop.setConnectionMode("hosted");
  } catch (error) {
    showChooser();
    // Said where the button is, as an alert, like the local setup's failure.
    // It was a lowercase footnote in the status line -- which the welcome
    // screen hides, so nobody saw why pressing the button did nothing.
    cloudSetupError.textContent = `Couldn't open Lemma Cloud. Check your connection and try again.${error ? ` (${String(error)})` : ""}`;
    cloudSetupError.hidden = false;
    appendLog(`ERROR ${String(error)}`);
  }
});

// ---- while it downloads ---------------------------------------------------
// The two questions a new local install can be asked before its server is up:
// what to call you, and what you do. Each answer is kept by the shell as soon
// as it is given (`remember_first_run`), so the download finishing never
// loses one; the way in takes them and skips those steps.
//
// Choosing local rebuilds this window for the new mode, so this page loads
// again a moment after "Install local services". What has been asked so far
// is therefore kept here too, and asked from where it stopped whenever this
// page shows a local start that is still going.
const waitEl = document.getElementById("while-you-wait");
const waitNameForm = document.getElementById("wait-name");
const waitNameInput = document.getElementById("wait-first-name");
const waitWorkForm = document.getElementById("wait-work");
const waitThanks = document.getElementById("wait-thanks");
const waitAnswers = { first_name: "", jobs: [] };
const ASKING_KEY = "lemma.first-run.asking";
/* What each stage of the questions is called, for the region around them. */
const WAIT_LABELS = { name: "wait-name-label", work: "wait-work-label", done: "wait-kicker" };
/* A page that left while asking -- for the workspace, or because the window
   was rebuilt -- marks what it kept. The rebuild's new page comes back within
   seconds and carries on; anything later is another start, which must not
   find a question from a setup that already went to the workspace. */
const RESUME_AFTER_LEAVING_MS = 15000;
let readyWhileAsking = false;
let askingStarted = false;
function readAsking() {
  try {
    const kept = JSON.parse(localStorage.getItem(ASKING_KEY) || "null");
    if (!kept || typeof kept !== "object" || !["name", "work", "done"].includes(kept.stage)) return null;
    if (typeof kept.left_at === "number" && !(Date.now() - kept.left_at < RESUME_AFTER_LEAVING_MS)) {
      localStorage.removeItem(ASKING_KEY);
      return null;
    }
    return kept;
  } catch {
    return null;
  }
}
function writeAsking(kept) {
  try {
    if (kept) localStorage.setItem(ASKING_KEY, JSON.stringify(kept));
    else localStorage.removeItem(ASKING_KEY);
  } catch {
    /* Asked once more after a reload, at worst. */
  }
}
/* The shell opens a ready workspace by itself, and would take the window from
   somebody mid-answer. So while a question is on screen it is asked not to;
   this page opens the workspace when they are done. Each question renews the
   hold, which the shell also lets lapse on its own after long enough that
   only a page that has stopped working could need it to. */
let holdingOpen = false;
function holdOpen(holding) {
  if (!holding && !holdingOpen) return;
  holdingOpen = holding;
  Promise.resolve(window.lemmaDesktop.holdFirstRunOpen?.(holding))
    .catch((error) => appendLog(`ERROR ${String(error)}`));
}
function showAskingStage(stage, { focus = true } = {}) {
  askingStarted = true;
  scene.classList.add("asking");
  waitEl.hidden = false;
  waitEl.setAttribute("aria-labelledby", WAIT_LABELS[stage]);
  waitNameForm.hidden = stage !== "name";
  waitWorkForm.hidden = stage !== "work";
  waitThanks.hidden = stage !== "done";
  if (stage !== "done") holdOpen(true);
  if (focus && stage === "name") waitNameInput.focus({ preventScroll: true });
  if (focus && stage === "work") waitWorkForm.querySelector("button[data-job]")?.focus({ preventScroll: true });
  if (stage === "done") {
    const name = waitAnswers.first_name;
    const thanks = name
      ? `Thanks, ${name}. Your Lemma will be ready when this finishes.`
      : "Your Lemma will be ready when this finishes.";
    // Written once the line is showing, not with it: a status region that
    // appears already holding its words is not announced.
    waitThanks.textContent = "";
    setTimeout(() => { if (!waitThanks.hidden) waitThanks.textContent = thanks; }, 100);
    // The button pressed has just gone. The region, now named for the wait,
    // keeps a keyboard where it was rather than on the page itself.
    if (focus) waitEl.focus({ preventScroll: true });
  }
}
/* Picks the questions up after the window was rebuilt, and steps them aside
   for an error: then the error is what the window is for, and its way out
   must stay in view. */
function syncAskingWith(state) {
  const kept = readAsking();
  // A question still unanswered is asked again even when the server is
  // already up -- the open waits for it, as it would have without the reload.
  // Only a finished set ("done") has nothing left to hold the open for.
  const unanswered = kept && kept.stage !== "done";
  if (!askingStarted && kept && state.mode === "local" && (!state.ready || unanswered) && !isShuttingDown) {
    waitAnswers.first_name = typeof kept.first_name === "string" ? kept.first_name : "";
    // Picked up here, by this page, so it no longer counts as left behind.
    writeAsking({ stage: kept.stage, first_name: waitAnswers.first_name });
    showAskingStage(kept.stage, { focus: kept.stage !== "done" });
  }
  if (!askingStarted) return;
  waitEl.hidden = Boolean(state.error);
  scene.classList.toggle("asking", !waitEl.hidden);
}
function waitingOnAnswers() {
  return !waitEl.hidden && waitThanks.hidden;
}
/* Choosing local rebuilds the window, so the field this would focus is about
   to be replaced; the page that comes back focuses its own. Only a start that
   keeps this page -- the mode was local already -- focuses it here. */
function askWhileWaiting({ windowRebuilds }) {
  writeAsking({ stage: "name", first_name: "" });
  showAskingStage("name", { focus: !windowRebuilds });
  // The button pressed has gone; until the new page takes over, the keyboard
  // waits on the questions rather than on nothing.
  if (windowRebuilds) waitEl.focus({ preventScroll: true });
}
function stopAsking() {
  askingStarted = false;
  writeAsking(null);
  holdOpen(false);
  waitEl.hidden = true;
  scene.classList.remove("asking");
}
/* Each save is the whole set of answers so far, so they must land in the
   order they were given: a later one overtaken by an earlier one would drop
   the jobs just picked. One after another, and the open waits for the last. */
let answersSaved = Promise.resolve();
let openingWorkspace = false;
function keepAnswers() {
  if (openingWorkspace) return answersSaved;
  if (!waitAnswers.first_name && waitAnswers.jobs.length === 0) return answersSaved;
  const answers = { first_name: waitAnswers.first_name, jobs: [...waitAnswers.jobs] };
  answersSaved = answersSaved
    .then(() => window.lemmaDesktop.rememberFirstRun?.(answers))
    .catch((error) => appendLog(`ERROR ${String(error)}`));
  return answersSaved;
}
/* Every save started so far, landed -- including one started while waiting. */
async function answersLanded() {
  for (let landed = null; landed !== answersSaved; ) {
    landed = answersSaved;
    await landed;
  }
}
/* Opening ends the questions, for both ways of opening. From the moment it
   starts nothing more is taken, and every answer already given lands before
   the workspace -- which reads them as it loads -- is opened: a wait on the
   saves as they stood when it started missed an answer given during it. Then
   the server is asked about again, because the shell opens the workspace
   without checking it is up. If it went while the saves landed, the
   questions come back and this says not to open. */
async function readyToOpen() {
  openingWorkspace = true;
  waitEl.inert = true;
  await answersLanded();
  if (!lastState?.ready || lastState.error) {
    giveQuestionsBack();
    return false;
  }
  writeAsking(null);
  return true;
}
/* Opening did not happen -- the server went, or the window would not open --
   so the questions take answers again, from where they were, and a reload
   still finds them there. */
function giveQuestionsBack() {
  openingWorkspace = false;
  waitEl.inert = false;
  if (!askingStarted || waitEl.hidden) return;
  const stage = !waitNameForm.hidden ? "name" : !waitWorkForm.hidden ? "work" : "done";
  writeAsking({ stage, first_name: waitAnswers.first_name });
  if (stage !== "done") holdOpen(true);
}
function finishAsking() {
  writeAsking({ stage: "done", first_name: waitAnswers.first_name });
  showAskingStage("done");
  // Nothing is left to be asked, so the shell may open the workspace again --
  // once the last answer has landed, since the workspace reads them as it
  // loads.
  answersLanded().then(() => { if (!waitingOnAnswers()) holdOpen(false); });
  if (readyWhileAsking) { readyWhileAsking = false; scheduleReadyOpen(); }
}
/* Leaving the page -- for the workspace, or for the rebuilt window -- ends
   this page's hold, and marks what it kept as left (see readAsking). */
window.addEventListener("pagehide", () => {
  holdOpen(false);
  const kept = readAsking();
  if (kept) writeAsking({ ...kept, left_at: Date.now() });
});
waitNameForm.addEventListener("submit", (event) => {
  event.preventDefault();
  waitAnswers.first_name = waitNameInput.value.trim().slice(0, 100);
  keepAnswers();
  writeAsking({ stage: "work", first_name: waitAnswers.first_name });
  showAskingStage("work");
});
for (const chip of waitWorkForm.querySelectorAll("button[data-job]")) {
  chip.addEventListener("click", () => {
    const on = chip.getAttribute("aria-pressed") !== "true";
    chip.setAttribute("aria-pressed", String(on));
  });
}
waitWorkForm.addEventListener("submit", (event) => {
  event.preventDefault();
  waitAnswers.jobs = [...waitWorkForm.querySelectorAll('button[data-job][aria-pressed="true"]')]
    .map((chip) => chip.dataset.job);
  keepAnswers();
  finishAsking();
});
document.getElementById("wait-skip").addEventListener("click", finishAsking);

// ---- boot ----------------------------------------------------------------
shownLine = openIntent === "quit" ? "Stopping Lemma."
  : openIntent === "stop" ? VOICE.stopping[0] : VOICE.boot[0];
lineEl.textContent = shownLine;
truth.textContent = "";
window.lemmaDesktop.onLog(appendLog);
window.lemmaDesktop.onState(renderState);
refreshDiagnosticLog();
// The shell owns launch and connection-mode startup. Loading a document is
// only observation: an automatic start here races the shell's request.
// Explicit Start and Retry buttons still send their own user actions.
window.lemmaDesktop.getState().then((s) => {
  bootMode = s?.mode;
  if (openIntent === "quit") {
    renderState(s);
  } else if (s && s.mode === "undecided") {
    showChooser();
  } else if (openIntent === "stop") {
    // Say what is actually happening, and never offer to start what the
    // user is in the middle of stopping.
    say(VOICE.stopping[0]);
    truth.textContent = VOICE.stopping[1];
    openBtn.hidden = true;
    progressEl.classList.add("active");
    bar.style.width = "100%";
  } else {
    renderState(s);
  }
});
