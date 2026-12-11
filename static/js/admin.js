import { initializeApp } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js";
import {
  getAuth,
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut,
} from "https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js";

const loginCard = document.getElementById("loginCard");
const loginForm = document.getElementById("loginForm");
const loginBtn = document.getElementById("loginBtn");
const loginAlert = document.getElementById("loginAlert");
const adminEmailInput = document.getElementById("adminEmail");
const adminPasswordInput = document.getElementById("adminPassword");

const adminIdentity = document.getElementById("adminIdentity");
const logoutBtn = document.getElementById("logoutBtn");
const dashboardMain = document.getElementById("dashboardMain");

const statRegistered = document.getElementById("statRegistered");
const statActiveLinks = document.getElementById("statActiveLinks");
const statTeams = document.getElementById("statTeams");

const searchInput = document.getElementById("searchInput");
const refreshBtn = document.getElementById("refreshBtn");
const exportCsvBtn = document.getElementById("exportCsvBtn");

const dashboardAlert = document.getElementById("dashboardAlert");
const dashboardSuccess = document.getElementById("dashboardSuccess");
const playersTableBody = document.getElementById("playersTableBody");

const editModalBackdrop = document.getElementById("editModalBackdrop");
const editModalUid = document.getElementById("editModalUid");
const editPlayerForm = document.getElementById("editPlayerForm");
const editGameName = document.getElementById("editGameName");
const editTeam = document.getElementById("editTeam");
const editRealName = document.getElementById("editRealName");
const editContact = document.getElementById("editContact");
const editStatus = document.getElementById("editStatus");
const cancelEditBtn = document.getElementById("cancelEditBtn");

let firebaseAuth = null;
let currentUser = null;
let currentPlayers = [];
let activeLinksCount = 0;
let editingUid = null;
let refreshIntervalId = null;
let isFetchingPlayers = false;

function showBanner(el, message) {
  el.textContent = message;
  el.classList.add("is-visible");
}

function hideBanner(el) {
  el.textContent = "";
  el.classList.remove("is-visible");
}

function formatTimestamp(epochSeconds) {
  if (!epochSeconds) return "—";
  return new Date(epochSeconds * 1000).toLocaleString();
}

function sanitizeCsvCell(value) {
  const str = String(value ?? "");
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  return `"${safe.replace(/"/g, '""')}"`;
}

async function apiFetch(path, options = {}) {
  if (!currentUser) {
    throw new Error("Not signed in.");
  }
  const token = await currentUser.getIdToken();
  const headers = {
    ...(options.headers || {}),
    Authorization: `Bearer ${token}`,
  };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(path, { ...options, headers });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return body;
}

async function copyText(text, label) {
  const copied = await window.tmrCopyToClipboard(text);
  if (copied) {
    hideBanner(dashboardAlert);
    showBanner(dashboardSuccess, `${label} copied to clipboard.`);
    setTimeout(() => hideBanner(dashboardSuccess), 2500);
  } else {
    showBanner(dashboardAlert, "Automatic copy was blocked; copy from the prompt dialog.");
  }
}

function updateStats() {
  const uniqueTeams = new Set(
    currentPlayers.map((p) => p.team.trim().toLowerCase()).filter(Boolean)
  );
  statRegistered.textContent = String(currentPlayers.length);
  statActiveLinks.textContent = String(activeLinksCount);
  statTeams.textContent = String(uniqueTeams.size);
}

function renderPlayersTable() {
  const query = searchInput.value.trim().toLowerCase();
  const filtered = currentPlayers.filter((p) => {
    if (!query) return true;
    return (
      p.uid.toLowerCase().includes(query) ||
      p.game_name.toLowerCase().includes(query) ||
      p.team.toLowerCase().includes(query)
    );
  });

  playersTableBody.innerHTML = "";

  if (filtered.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 7;
    td.style.textAlign = "center";
    td.style.color = "var(--text-secondary)";
    td.textContent =
      currentPlayers.length === 0
        ? "No players registered yet."
        : "No matching players found.";
    tr.appendChild(td);
    playersTableBody.appendChild(tr);
    return;
  }

  for (const player of filtered) {
    const tr = document.createElement("tr");

    const tdUid = document.createElement("td");
    tdUid.className = "mono";
    tdUid.textContent = player.uid;
    tr.appendChild(tdUid);

    const tdName = document.createElement("td");
    tdName.style.fontWeight = "700";
    tdName.textContent = player.game_name;
    tr.appendChild(tdName);

    const tdTeam = document.createElement("td");
    tdTeam.textContent = player.team;
    tr.appendChild(tdTeam);

    const tdExtra = document.createElement("td");
    tdExtra.style.color = "var(--text-secondary)";
    const extraParts = [player.real_name, player.contact].filter(Boolean);
    tdExtra.textContent = extraParts.length ? extraParts.join(" · ") : "—";
    tr.appendChild(tdExtra);

    const tdStatus = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `status-badge status-badge--${player.status}`;
    badge.textContent = player.status.replace("_", " ");
    tdStatus.appendChild(badge);
    if (player.is_link_active) {
      const livePill = document.createElement("span");
      livePill.className = "status-badge status-badge--registered";
      livePill.style.marginLeft = "6px";
      livePill.textContent = "Live";
      tdStatus.appendChild(livePill);
    }
    tr.appendChild(tdStatus);

    const tdTime = document.createElement("td");
    tdTime.style.color = "var(--text-secondary)";
    tdTime.textContent = formatTimestamp(player.registered_at);
    tr.appendChild(tdTime);

    const tdActions = document.createElement("td");
    const row = document.createElement("div");
    row.className = "action-row";

    const pushBtn = document.createElement("button");
    pushBtn.type = "button";
    pushBtn.className = "btn btn--secondary btn--sm";
    pushBtn.textContent = "Copy Push";
    pushBtn.addEventListener("click", () =>
      copyText(player.push_url, `Push link (${player.game_name})`)
    );

    const viewBtn = document.createElement("button");
    viewBtn.type = "button";
    viewBtn.className = "btn btn--secondary btn--sm";
    viewBtn.textContent = "Copy View";
    viewBtn.addEventListener("click", () =>
      copyText(player.view_url, `View link (${player.game_name})`)
    );

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn--secondary btn--sm";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => openEditModal(player));

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "btn btn--danger btn--sm";
    deleteBtn.textContent = "Delete";
    deleteBtn.addEventListener("click", () => handleDeletePlayer(player));

    row.append(pushBtn, viewBtn, editBtn, deleteBtn);
    tdActions.appendChild(row);
    tr.appendChild(tdActions);
    playersTableBody.appendChild(tr);
  }
}

async function loadPlayers(silent = false) {
  if (!currentUser || isFetchingPlayers) return;
  isFetchingPlayers = true;
  if (!silent) {
    hideBanner(dashboardAlert);
  }
  try {
    const data = await apiFetch("/api/players");
    currentPlayers = data.players || [];
    activeLinksCount =
      typeof data.active_links_count === "number"
        ? data.active_links_count
        : currentPlayers.filter((p) => p.is_link_active).length;
    updateStats();
    renderPlayersTable();
    if (silent) {
      hideBanner(dashboardAlert);
    }
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  } finally {
    isFetchingPlayers = false;
  }
}

function openEditModal(player) {
  editingUid = player.uid;
  editModalUid.textContent = `UID: ${player.uid}`;
  editGameName.value = player.game_name;
  editTeam.value = player.team;
  editRealName.value = player.real_name || "";
  editContact.value = player.contact || "";
  editStatus.value = player.status || "registered";
  editModalBackdrop.classList.add("is-open");
}

function closeEditModal() {
  editingUid = null;
  editModalBackdrop.classList.remove("is-open");
}

async function handleDeletePlayer(player) {
  const confirmed = window.confirm(
    `Delete ${player.game_name} (UID ${player.uid})?`
  );
  if (!confirmed) return;

  try {
    await apiFetch(`/api/player/${encodeURIComponent(player.uid)}`, {
      method: "DELETE",
    });
    showBanner(dashboardSuccess, `Removed ${player.game_name} (${player.uid}).`);
    await loadPlayers();
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
}

function exportCsv() {
  if (currentPlayers.length === 0) {
    showBanner(dashboardAlert, "No players to export.");
    return;
  }

  const headers = [
    "UID",
    "Game Name",
    "Team",
    "Real Name",
    "Contact",
    "Status",
    "Stream ID",
    "Push URL",
    "View URL",
    "Registered At",
  ];

  const rows = currentPlayers.map((p) =>
    [
      p.uid,
      p.game_name,
      p.team,
      p.real_name,
      p.contact,
      p.status,
      p.stream_id,
      p.push_url,
      p.view_url,
      p.registered_at ? new Date(p.registered_at * 1000).toISOString() : "",
    ]
      .map(sanitizeCsvCell)
      .join(",")
  );

  const csvContent = [headers.map(sanitizeCsvCell).join(","), ...rows].join("\n");
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "tmr_players.csv";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

async function initAdmin() {
  let cfg;
  try {
    const res = await fetch("/api/config");
    cfg = await res.json();
  } catch {
    showBanner(loginAlert, "Failed to load application configuration.");
    return;
  }

  if (!cfg.firebase || !cfg.firebase.apiKey || !cfg.firebase.authDomain || !cfg.firebase.projectId) {
    showBanner(
      loginAlert,
      "Firebase Web SDK environment variables (FIREBASE_WEB_API_KEY, FIREBASE_WEB_AUTH_DOMAIN, FIREBASE_WEB_PROJECT_ID) are not configured on the backend."
    );
    loginBtn.disabled = true;
    return;
  }

  const fbApp = initializeApp(cfg.firebase);
  firebaseAuth = getAuth(fbApp);

  onAuthStateChanged(firebaseAuth, async (user) => {
    currentUser = user;
    if (refreshIntervalId) {
      clearInterval(refreshIntervalId);
      refreshIntervalId = null;
    }
    if (user) {
      loginCard.classList.add("hidden");
      dashboardMain.classList.remove("hidden");
      logoutBtn.classList.remove("hidden");
      adminIdentity.classList.remove("hidden");
      adminIdentity.textContent = user.email || user.uid;
      await loadPlayers(false);
      refreshIntervalId = setInterval(() => {
        if (document.visibilityState === "visible") {
          loadPlayers(true);
        }
      }, 2000);
    } else {
      dashboardMain.classList.add("hidden");
      logoutBtn.classList.add("hidden");
      adminIdentity.classList.add("hidden");
      loginCard.classList.remove("hidden");
    }
  });
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideBanner(loginAlert);
  if (!firebaseAuth) return;

  loginBtn.disabled = true;
  loginBtn.textContent = "Signing in...";
  try {
    await signInWithEmailAndPassword(
      firebaseAuth,
      adminEmailInput.value.trim(),
      adminPasswordInput.value
    );
  } catch (err) {
    showBanner(loginAlert, err?.message || "Authentication failed.");
  } finally {
    loginBtn.disabled = false;
    loginBtn.textContent = "Sign In";
  }
});

logoutBtn.addEventListener("click", async () => {
  if (firebaseAuth) {
    await signOut(firebaseAuth);
  }
});

refreshBtn.addEventListener("click", () => loadPlayers(false));
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && currentUser) {
    loadPlayers(true);
  }
});
searchInput.addEventListener("input", renderPlayersTable);
exportCsvBtn.addEventListener("click", exportCsv);
cancelEditBtn.addEventListener("click", closeEditModal);

editModalBackdrop.addEventListener("click", (event) => {
  if (event.target === editModalBackdrop) {
    closeEditModal();
  }
});

editPlayerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!editingUid) return;

  try {
    await apiFetch(`/api/player/${encodeURIComponent(editingUid)}`, {
      method: "PUT",
      body: JSON.stringify({
        game_name: editGameName.value.trim(),
        team: editTeam.value.trim(),
        real_name: editRealName.value.trim(),
        contact: editContact.value.trim(),
        status: editStatus.value,
      }),
    });
    closeEditModal();
    showBanner(dashboardSuccess, `Updated player ${editingUid}.`);
    await loadPlayers();
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
});

initAdmin();
