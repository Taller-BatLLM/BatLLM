const byId = (id) => document.getElementById(id);
const token = window.location.pathname.split("/").filter(Boolean).pop();
const languageButtons = document.querySelectorAll("[data-language]");
const POLL_INTERVAL_MS = 800;
const RETRY_DELAYS_MS = [800, 1600, 3200, 5000];
const STATE_TIMEOUT_MS = 8000;
const POST_TIMEOUT_MS = 10000;

let language = "en";
try { if (localStorage.getItem("batllm-language") === "es") language = "es"; } catch (_) {}
let currentState = null;
let connection = "connecting";
let stateError = null;
let terminalError = null;
let notice = null;
let submitting = false;
let submissionStarting = false;
let pendingSubmission = null;
let acceptedSubmission = null;
let retryIndex = 0;
let pollTimer = null;
let pollInFlight = false;
let pollingPaused = false;
let refreshRequested = false;
let stopped = false;
let stateRequestSequence = 0;
let appliedSnapshotSequence = 0;
let activeStateController = null;
let activePostController = null;
const pollIdleWaiters = [];

function t(key) {
  return translations[language][key] || translations.en[key] || translations[language].stateError;
}

function renderBot(bot) {
  const node = byId("bot-" + bot.id);
  node.style.left = (bot.x * 100) + "%";
  node.style.top = (bot.y * 100) + "%";
  node.querySelector(".arrow").style.transform = "rotate(" + bot.rot + "deg)";
  node.classList.toggle("shield", bot.shield);
  node.querySelector(".bot-tag").textContent = "Bot " + bot.id;
  byId("health-" + bot.id).textContent = bot.health + " HP";
  byId("position-" + bot.id).textContent = "X: " + bot.x.toFixed(3) + " · Y: " + bot.y.toFixed(3);
  byId("rotation-" + bot.id).textContent = t("rotation") + ": " + bot.rot.toFixed(0) + "°";
  byId("shield-" + bot.id).textContent = t("shield") + ": " + t(bot.shield ? "on" : "off");
  byId("command-" + bot.id).textContent = t("lastCommand") + ": " + (bot.last_cmd || "—");
}

function errorKey(payload, fallback) {
  const key = payload && payload.error_code;
  return key && Object.hasOwn(translations.en, key) ? key : fallback;
}

function isValidSnapshot(payload) {
  if (!payload || typeof payload !== "object") return false;
  if (!Number.isInteger(payload.player_id) || ![1, 2].includes(payload.player_id)) return false;
  if (!Number.isInteger(payload.game) || !Number.isInteger(payload.round)) return false;
  if (!Array.isArray(payload.players) || payload.players.length !== 2) return false;
  if (!Array.isArray(payload.bots) || payload.bots.length !== 2) return false;
  if (!payload.players.some(player => player && player.id === payload.player_id && typeof player.ready === "boolean")) return false;
  if (!payload.players.some(player => player && player.id !== payload.player_id && typeof player.ready === "boolean")) return false;
  if (typeof payload.round_active !== "boolean" || typeof payload.phase !== "string") return false;
  return payload.bots.every(bot => bot && ["id", "x", "y", "rot", "health"].every(key => Number.isFinite(bot[key]))
    && typeof bot.shield === "boolean");
}

function snapshotShowsSubmission(snapshot, baseline) {
  const me = snapshot.players.find(player => player.id === snapshot.player_id);
  if (me && me.ready) return true;
  if (snapshot.game > baseline.game) return true;
  return snapshot.game === baseline.game && snapshot.round > baseline.round;
}

function reconcileSubmission(snapshot) {
  if (pendingSubmission) {
    if (snapshotShowsSubmission(snapshot, pendingSubmission)) {
      // The snapshot proves that this player submitted, but it cannot identify
      // the exact prompt when the same invitation is open in another tab.
      // Keep the textarea unchanged; never discard an ambiguous draft.
      notice = "promptAcceptedReconciled";
    } else {
      // The authoritative snapshot does not show acceptance. Do not resend;
      // the player may explicitly retry and the server guards duplicate prompts.
      notice = "promptOutcomeUnknown";
    }
    pendingSubmission = null;
  }
  if (acceptedSubmission && snapshotShowsSubmission(snapshot, acceptedSubmission)) {
    acceptedSubmission = null;
  }
}

function setTerminalError(key) {
  terminalError = key;
  stateError = key;
  stopped = true;
  connection = key === "invalid_token" ? "invalid_token" : "connectionError";
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  if (activeStateController) activeStateController.abort();
  render();
}

function render() {
  document.documentElement.lang = language;
  document.querySelectorAll("[data-i18n]").forEach(node => {
    node.textContent = t(node.dataset.i18n);
  });
  byId("languages").setAttribute("aria-label", t("language"));
  byId("arena").setAttribute("aria-label", t("arena"));
  languageButtons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.language === language)));

  const connectionNode = byId("connection");
  const connectionLabel = t(connection);
  if (connectionNode.textContent !== connectionLabel) connectionNode.textContent = connectionLabel;
  if (connectionNode.dataset.state !== connection) connectionNode.dataset.state = connection;
  byId("prompt-label").textContent = t("instructions");
  byId("submit").textContent = t("submit");

  for (const id of [1, 2]) {
    byId("name-" + id).textContent = t("player") + " " + id;
    byId("command-" + id).textContent = t("lastCommand") + ": —";
    byId("ready-" + id).textContent = t("noPrompt");
  }

  let status = terminalError ? t(terminalError) : t("waitingState");
  if (!currentState) {
    byId("identity").textContent = t("connectingGame");
    for (const key of ["game", "round", "turn", "model"]) byId(key).textContent = t(key) + " —";
  } else {
    const state = currentState;
    const me = state.players.find(player => player.id === state.player_id);
    const opponent = state.players.find(player => player.id !== state.player_id);
    byId("identity").textContent = t("identity") + " " + state.player_id;
    byId("game").textContent = t("game") + " " + state.game;
    byId("round").textContent = t("round") + " " + state.round + " / " + state.total_rounds;
    byId("turn").textContent = state.round_active
      ? t("turn") + " " + Math.min(state.turn + 1, state.turns_per_round) + " / " + state.turns_per_round
      : t("waitingRound");
    byId("model").textContent = t("model") + ": " + (state.model || "Ollama");
    state.bots.forEach(renderBot);
    state.players.forEach(player => {
      byId("player-" + player.id).classList.toggle("active", player.id === state.player_id);
      byId("ready-" + player.id).textContent = t(player.ready ? "received" : "noPrompt");
    });
    status = state.phase === "running" ? t("running")
      : me.ready ? t("waitingOpponent").replace("{id}", opponent.id)
      : t(opponent.ready ? "opponentReady" : "waitingPrompts");
  }
  if (terminalError) status = t(terminalError);
  byId("status").textContent = status;

  const prompt = byId("prompt");
  const me = currentState && currentState.players.find(player => player.id === currentState.player_id);
  const gameBusy = Boolean(currentState && (currentState.phase === "running" || currentState.round_active || (me && me.ready)));
  const canSubmit = Boolean(currentState && connection === "connected" && !terminalError
    && !submitting && !submissionStarting && !pendingSubmission && !acceptedSubmission
    && !gameBusy);
  // Keep the draft editable while connecting/reconnecting. Only terminal link
  // errors disable editing; sending and game-state locks affect submission only.
  prompt.disabled = Boolean(terminalError);
  byId("submit").disabled = !canSubmit;

  const visibleNotice = notice || (stateError ? stateError : null);
  const noticeNode = byId("notice");
  const noticeText = visibleNotice ? t(visibleNotice) : "";
  if (noticeNode.textContent !== noticeText) noticeNode.textContent = noticeText;
}

function schedulePoll(delay) {
  if (stopped || terminalError || pollingPaused || pollTimer !== null) return;
  pollTimer = window.setTimeout(() => {
    pollTimer = null;
    refresh();
  }, delay);
}

function requestImmediateRefresh() {
  if (stopped || terminalError) return;
  refreshRequested = true;
  if (pollingPaused || pollInFlight) return;
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  refreshRequested = false;
  schedulePoll(0);
}

function settlePollWaiters() {
  while (pollIdleWaiters.length) pollIdleWaiters.shift()();
}

function waitForPollIdle() {
  if (!pollInFlight) return Promise.resolve();
  return new Promise(resolve => pollIdleWaiters.push(resolve));
}

async function readPayload(response) {
  try {
    return await response.json();
  } catch (_) {
    return null;
  }
}

async function refresh() {
  if (stopped || terminalError || pollingPaused) return;
  if (pollInFlight) {
    refreshRequested = true;
    return;
  }

  pollInFlight = true;
  const sequence = ++stateRequestSequence;
  const controller = new AbortController();
  activeStateController = controller;
  const timeoutId = window.setTimeout(() => controller.abort(), STATE_TIMEOUT_MS);
  let nextDelay = POLL_INTERVAL_MS;

  try {
    const response = await fetch("/api/v1/state/" + encodeURIComponent(token), {
      cache: "no-store",
      signal: controller.signal,
    });
    const payload = await readPayload(response);

    if (!response.ok) {
      if (response.status === 403 && payload && payload.error_code === "invalid_token") {
        setTerminalError("invalid_token");
        return;
      }
      // Server failures, timeouts and rate limits are transient. Other 4xx
      // responses are terminal because repeating the same request cannot fix them.
      if (response.status >= 500 || response.status === 408 || response.status === 429) {
        throw new Error("temporary_state_error");
      }
      setTerminalError(errorKey(payload, "stateError"));
      return;
    }

    if (!isValidSnapshot(payload)) throw new Error("invalid_state_snapshot");
    if (currentState && payload.player_id !== currentState.player_id) {
      setTerminalError("identityMismatch");
      return;
    }
    if (sequence < appliedSnapshotSequence) return;

    appliedSnapshotSequence = sequence;
    currentState = payload;
    connection = "connected";
    stateError = null;
    retryIndex = 0;
    reconcileSubmission(payload);
    nextDelay = POLL_INTERVAL_MS;
  } catch (_) {
    if (!stopped && !terminalError) {
      stateError = "stateError";
      connection = currentState ? "reconnecting" : "connecting";
      nextDelay = RETRY_DELAYS_MS[Math.min(retryIndex, RETRY_DELAYS_MS.length - 1)];
      retryIndex = Math.min(retryIndex + 1, RETRY_DELAYS_MS.length - 1);
    }
  } finally {
    window.clearTimeout(timeoutId);
    if (activeStateController === controller) activeStateController = null;
    pollInFlight = false;
    settlePollWaiters();
    render();

    if (stopped || terminalError || pollingPaused) return;
    if (refreshRequested) {
      refreshRequested = false;
      if (pollTimer !== null) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
      schedulePoll(0);
    } else {
      schedulePoll(nextDelay);
    }
  }
}

function canSubmitCurrentPrompt() {
  if (!currentState || connection !== "connected" || terminalError || submitting || pendingSubmission || acceptedSubmission) return false;
  const me = currentState.players.find(player => player.id === currentState.player_id);
  return Boolean(me && !me.ready && !currentState.round_active && currentState.phase !== "running");
}

async function submitPrompt(event) {
  event.preventDefault();
  const promptNode = byId("prompt");
  const prompt = promptNode.value;
  if (!prompt.trim() || !canSubmitCurrentPrompt() || submissionStarting) return;

  submissionStarting = true;
  render();
  await waitForPollIdle();

  if (!canSubmitCurrentPrompt()) {
    submissionStarting = false;
    render();
    return;
  }

  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  pollingPaused = true;
  submissionStarting = false;
  submitting = true;
  notice = "sending";
  render();

  const baseline = { game: currentState.game, round: currentState.round };
  const controller = new AbortController();
  activePostController = controller;
  const timeoutId = window.setTimeout(() => controller.abort(), POST_TIMEOUT_MS);

  try {
    const response = await fetch("/api/v1/prompts/" + encodeURIComponent(token), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
      signal: controller.signal,
    });
    const payload = await readPayload(response);

    if (response.ok && payload && payload.accepted === true) {
      // Clear only the exact text whose acceptance was confirmed. If the user
      // edited the textarea while the POST was in flight, preserve that draft.
      if (promptNode.value === prompt) promptNode.value = "";
      acceptedSubmission = baseline;
      notice = "promptAccepted";
    } else if (response.status === 409 && payload
      && ["duplicate_prompt", "round_active"].includes(payload.error_code)) {
      // These are domain conflicts, not network failures. Keep the draft and
      // refresh the authoritative game state without retrying the POST.
      notice = errorKey(payload, "submitError");
    } else if (response.status === 403 && payload && payload.error_code === "invalid_token") {
      setTerminalError("invalid_token");
    } else if (response.status >= 500 || response.status === 408 || response.status === 429
      || (response.ok && (!payload || payload.accepted !== true))) {
      pendingSubmission = { ...baseline, prompt };
      notice = "promptOutcomeUnknown";
    } else {
      notice = errorKey(payload, "submitError");
    }
  } catch (_) {
    // The server may have accepted the prompt before the response was lost.
    // Reconcile with GET; never automatically repeat this POST.
    pendingSubmission = { ...baseline, prompt };
    notice = "promptOutcomeUnknown";
  } finally {
    window.clearTimeout(timeoutId);
    if (activePostController === controller) activePostController = null;
    submitting = false;
    pollingPaused = false;
    render();
    requestImmediateRefresh();
  }
}

languageButtons.forEach(button => button.addEventListener("click", () => {
  language = button.dataset.language;
  try { localStorage.setItem("batllm-language", language); } catch (_) {}
  render();
}));

byId("prompt").addEventListener("input", render);
byId("prompt-form").addEventListener("submit", submitPrompt);
byId("help-button").addEventListener("click", () => byId("help-dialog").showModal());

window.addEventListener("pagehide", () => {
  stopped = true;
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  if (activeStateController) activeStateController.abort();
  if (activePostController) activePostController.abort();
});

render();
schedulePoll(0);
