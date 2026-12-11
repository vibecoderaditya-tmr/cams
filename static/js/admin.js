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
const unassignedBadge = document.getElementById("unassignedBadge");

const createTeamForm = document.getElementById("createTeamForm");
const newTeamNameInput = document.getElementById("newTeamNameInput");
const createTeamBtn = document.getElementById("createTeamBtn");
const createdTeamBox = document.getElementById("createdTeamBox");
const createdTeamCodeText = document.getElementById("createdTeamCodeText");
const copyCreatedCodeBtn = document.getElementById("copyCreatedCodeBtn");
const teamsGrid = document.getElementById("teamsGrid");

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
const editRealName = document.getElementById("editRealName");
const editContact = document.getElementById("editContact");
const editStatus = document.getElementById("editStatus");
const cancelEditBtn = document.getElementById("cancelEditBtn");

const assignTeamModalBackdrop = document.getElementById("assignTeamModalBackdrop");
const assignTeamModalUid = document.getElementById("assignTeamModalUid");
const assignTeamForm = document.getElementById("assignTeamForm");
const assignTeamSelect = document.getElementById("assignTeamSelect");
const cancelAssignTeamBtn = document.getElementById("cancelAssignTeamBtn");

const editTeamModalBackdrop = document.getElementById("editTeamModalBackdrop");
const editTeamModalCode = document.getElementById("editTeamModalCode");
const editTeamForm = document.getElementById("editTeamForm");
const editTeamNameInput = document.getElementById("editTeamNameInput");
const cancelEditTeamBtn = document.getElementById("cancelEditTeamBtn");

const teamMembersModalBackdrop = document.getElementById("teamMembersModalBackdrop");
const teamMembersTitle = document.getElementById("teamMembersTitle");
const teamMembersSub = document.getElementById("teamMembersSub");
const teamMembersList = document.getElementById("teamMembersList");
const closeTeamMembersBtn = document.getElementById("closeTeamMembersBtn");
const assignMemberInlineForm = document.getElementById("assignMemberInlineForm");
const unassignedPlayerSelect = document.getElementById("unassignedPlayerSelect");

let firebaseAuth = null;
let currentUser = null;
let currentPlayers = [];
let currentTeams = [];
let activeLinksCount = 0;
let unassignedCount = 0;
let editingUid = null;
let assigningPlayer = null;
let editingTeamCode = null;
let viewingTeamCode = null;
let lastCreatedCode = "";
let refreshIntervalId = null;
let isFetchingDashboard = false;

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
  statRegistered.textContent = String(currentPlayers.length);
  statActiveLinks.textContent = String(activeLinksCount);
  statTeams.textContent = String(currentTeams.length);
  unassignedBadge.textContent = `${unassignedCount} Unassigned`;
  unassignedBadge.className =
    unassignedCount > 0 ? "slot-pill slot-pill--full" : "slot-pill slot-pill--neutral";
}

function renderTeamsGrid() {
  teamsGrid.innerHTML = "";

  if (currentTeams.length === 0) {
    const empty = document.createElement("p");
    empty.className = "card__desc";
    empty.textContent = "No teams created yet. Create a team above to generate a Team Code.";
    teamsGrid.appendChild(empty);
    return;
  }

  for (const team of currentTeams) {
    const card = document.createElement("div");
    card.className = "team-card";

    const header = document.createElement("div");
    header.className = "team-card__header";

    const titleWrap = document.createElement("div");
    const nameEl = document.createElement("h3");
    nameEl.className = "team-card__name";
    nameEl.textContent = team.team_name;

    const codeEl = document.createElement("span");
    codeEl.className = "team-card__code mono";
    codeEl.textContent = team.team_code;

    titleWrap.append(nameEl, codeEl);

    const slotPill = document.createElement("span");
    slotPill.className =
      team.available_slots === 0 ? "slot-pill slot-pill--full" : "slot-pill";
    slotPill.textContent = `${team.member_count}/${team.max_capacity}`;

    header.append(titleWrap, slotPill);

    const metrics = document.createElement("div");
    metrics.className = "team-card__metrics";
    metrics.textContent = `Slots Free: ${team.available_slots} · Live: ${team.live_count} · Offline: ${team.offline_count}`;

    const createdEl = document.createElement("div");
    createdEl.className = "form-hint";
    createdEl.textContent = `Created: ${formatTimestamp(team.created_at)}`;

    const actions = document.createElement("div");
    actions.className = "action-row";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn--secondary btn--sm";
    copyBtn.textContent = "Copy Code";
    copyBtn.addEventListener("click", () =>
      copyText(team.team_code, `Team Code (${team.team_name})`)
    );

    const membersBtn = document.createElement("button");
    membersBtn.type = "button";
    membersBtn.className = "btn btn--secondary btn--sm";
    membersBtn.textContent = "View Members";
    membersBtn.addEventListener("click", () => openTeamMembersModal(team.team_code));

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn--secondary btn--sm";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => openEditTeamModal(team));

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "btn btn--danger btn--sm";
    deleteBtn.textContent = "Delete";
    deleteBtn.addEventListener("click", () => handleDeleteTeam(team));

    actions.append(copyBtn, membersBtn, editBtn, deleteBtn);
    card.append(header, metrics, createdEl, actions);
    teamsGrid.appendChild(card);
  }
}

function renderPlayersTable() {
  const query = searchInput.value.trim().toLowerCase();
  const filtered = currentPlayers.filter((p) => {
    if (!query) return true;
    return (
      p.uid.toLowerCase().includes(query) ||
      p.game_name.toLowerCase().includes(query) ||
      (p.team || "").toLowerCase().includes(query) ||
      (p.team_code || "").toLowerCase().includes(query)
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
    if (player.team_code) {
      const teamLabel = document.createElement("div");
      teamLabel.textContent = player.team || player.team_code;
      const codeLabel = document.createElement("div");
      codeLabel.className = "form-hint mono";
      codeLabel.textContent = player.team_code;
      tdTeam.append(teamLabel, codeLabel);
    } else {
      const unassigned = document.createElement("span");
      unassigned.className = "status-badge status-badge--disqualified";
      unassigned.textContent = "Unassigned";
      tdTeam.appendChild(unassigned);
    }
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

    const teamBtn = document.createElement("button");
    teamBtn.type = "button";
    teamBtn.className = "btn btn--secondary btn--sm";
    teamBtn.textContent = player.team_code ? "Move Team" : "Assign Team";
    teamBtn.addEventListener("click", () => openAssignTeamModal(player));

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

    row.append(pushBtn, viewBtn, teamBtn, editBtn, deleteBtn);
    tdActions.appendChild(row);
    tr.appendChild(tdActions);
    playersTableBody.appendChild(tr);
  }
}

async function loadDashboard(silent = false) {
  if (!currentUser || isFetchingDashboard) return;
  isFetchingDashboard = true;
  if (!silent) {
    hideBanner(dashboardAlert);
  }
  try {
    const [playersData, teamsData] = await Promise.all([
      apiFetch("/api/players"),
      apiFetch("/api/admin/teams"),
    ]);
    currentPlayers = playersData.players || [];
    activeLinksCount =
      typeof playersData.active_links_count === "number"
        ? playersData.active_links_count
        : currentPlayers.filter((p) => p.is_link_active).length;
    unassignedCount =
      typeof playersData.unassigned_count === "number"
        ? playersData.unassigned_count
        : currentPlayers.filter((p) => !p.team_code).length;
    currentTeams = teamsData.teams || [];

    updateStats();
    renderTeamsGrid();
    renderPlayersTable();
    if (viewingTeamCode && teamMembersModalBackdrop.classList.contains("is-open")) {
      await renderTeamMembersModal(viewingTeamCode);
    }
    if (silent) {
      hideBanner(dashboardAlert);
    }
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  } finally {
    isFetchingDashboard = false;
  }
}

function openEditModal(player) {
  editingUid = player.uid;
  editModalUid.textContent = `UID: ${player.uid}`;
  editGameName.value = player.game_name;
  editRealName.value = player.real_name || "";
  editContact.value = player.contact || "";
  editStatus.value = player.status || "registered";
  editModalBackdrop.classList.add("is-open");
}

function closeEditModal() {
  editingUid = null;
  editModalBackdrop.classList.remove("is-open");
}

function openAssignTeamModal(player) {
  const candidates = currentTeams.filter(
    (t) => t.team_code !== player.team_code && t.available_slots > 0
  );
  if (candidates.length === 0) {
    showBanner(
      dashboardAlert,
      "No other teams have open slots. Create a new team or free a slot first."
    );
    return;
  }

  assigningPlayer = player;
  assignTeamModalUid.textContent = `${player.game_name} (${player.uid}) · Current: ${
    player.team_code || "Unassigned"
  }`;
  assignTeamSelect.innerHTML = "";
  for (const team of candidates) {
    const opt = document.createElement("option");
    opt.value = team.team_code;
    opt.textContent = `${team.team_name} (${team.team_code}) – ${team.member_count}/${team.max_capacity}`;
    assignTeamSelect.appendChild(opt);
  }
  assignTeamModalBackdrop.classList.add("is-open");
}

function closeAssignTeamModal() {
  assigningPlayer = null;
  assignTeamModalBackdrop.classList.remove("is-open");
}

function openEditTeamModal(team) {
  editingTeamCode = team.team_code;
  editTeamModalCode.textContent = `Team Code: ${team.team_code}`;
  editTeamNameInput.value = team.team_name;
  editTeamModalBackdrop.classList.add("is-open");
}

function closeEditTeamModal() {
  editingTeamCode = null;
  editTeamModalBackdrop.classList.remove("is-open");
}

async function renderTeamMembersModal(code) {
  const detail = await apiFetch(`/api/admin/teams/${encodeURIComponent(code)}`);
  teamMembersTitle.textContent = `${detail.team_name} Members`;
  teamMembersSub.textContent = `Code: ${detail.team_code} · ${detail.member_count}/${detail.max_capacity} Players · Live: ${detail.live_count}`;
  teamMembersList.innerHTML = "";

  if (!detail.members || detail.members.length === 0) {
    const empty = document.createElement("p");
    empty.className = "card__desc";
    empty.textContent = "No players assigned to this team yet.";
    teamMembersList.appendChild(empty);
  } else {
    for (const m of detail.members) {
      const row = document.createElement("div");
      row.className = "member-row";

      const info = document.createElement("div");
      const title = document.createElement("div");
      title.style.fontWeight = "700";
      title.textContent = `${m.game_name} (${m.uid})`;

      const sub = document.createElement("div");
      sub.className = "form-hint";
      sub.textContent = `${m.is_link_active ? "LIVE" : "OFFLINE"} · Status: ${m.status} · Registered: ${formatTimestamp(m.registered_at)}`;
      info.append(title, sub);

      const actions = document.createElement("div");
      actions.className = "action-row";

      const pushBtn = document.createElement("button");
      pushBtn.type = "button";
      pushBtn.className = "btn btn--secondary btn--sm";
      pushBtn.textContent = "Copy Push";
      pushBtn.addEventListener("click", () =>
        copyText(m.push_url, `Push link (${m.game_name})`)
      );

      const viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "btn btn--secondary btn--sm";
      viewBtn.textContent = "Copy View";
      viewBtn.addEventListener("click", () =>
        copyText(m.view_url, `View link (${m.game_name})`)
      );

      const moveBtn = document.createElement("button");
      moveBtn.type = "button";
      moveBtn.className = "btn btn--secondary btn--sm";
      moveBtn.textContent = "Move";
      moveBtn.addEventListener("click", () => {
        const playerObj = currentPlayers.find((p) => p.uid === m.uid);
        if (playerObj) {
          closeTeamMembersModal();
          openAssignTeamModal(playerObj);
        }
      });

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn--danger btn--sm";
      removeBtn.textContent = "Remove";
      removeBtn.addEventListener("click", async () => {
        if (!window.confirm(`Remove ${m.game_name} (${m.uid}) from ${detail.team_name}?`)) {
          return;
        }
        try {
          await apiFetch(
            `/api/admin/teams/${encodeURIComponent(code)}/members/${encodeURIComponent(m.uid)}`,
            { method: "DELETE" }
          );
          showBanner(dashboardSuccess, `Removed ${m.game_name} from ${detail.team_name}.`);
          await loadDashboard(false);
        } catch (err) {
          showBanner(dashboardAlert, err.message);
        }
      });

      actions.append(pushBtn, viewBtn, moveBtn, removeBtn);
      row.append(info, actions);
      teamMembersList.appendChild(row);
    }
  }

  const unassignedPlayers = currentPlayers.filter((p) => !p.team_code);
  unassignedPlayerSelect.innerHTML = "";
  if (detail.available_slots === 0 || unassignedPlayers.length === 0) {
    assignMemberInlineForm.classList.add("hidden");
  } else {
    assignMemberInlineForm.classList.remove("hidden");
    for (const p of unassignedPlayers) {
      const opt = document.createElement("option");
      opt.value = p.uid;
      opt.textContent = `${p.game_name} (${p.uid})`;
      unassignedPlayerSelect.appendChild(opt);
    }
  }
}

async function openTeamMembersModal(code) {
  viewingTeamCode = code;
  try {
    await renderTeamMembersModal(code);
    teamMembersModalBackdrop.classList.add("is-open");
  } catch (err) {
    viewingTeamCode = null;
    showBanner(dashboardAlert, err.message);
  }
}

function closeTeamMembersModal() {
  viewingTeamCode = null;
  teamMembersModalBackdrop.classList.remove("is-open");
}

async function handleDeleteTeam(team) {
  const confirmed = window.confirm(
    `Delete team "${team.team_name}" (${team.team_code})? Registered players and camera URLs will be kept as Unassigned.`
  );
  if (!confirmed) return;

  try {
    await apiFetch(`/api/admin/teams/${encodeURIComponent(team.team_code)}`, {
      method: "DELETE",
    });
    showBanner(
      dashboardSuccess,
      `Deleted team ${team.team_name}; members are now unassigned.`
    );
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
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
    await loadDashboard(false);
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
    "Team Code",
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
      p.team_code || "",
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
      await loadDashboard(false);
      refreshIntervalId = setInterval(() => {
        if (document.visibilityState === "visible") {
          loadDashboard(true);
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

createTeamForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const teamName = newTeamNameInput.value.trim();
  if (teamName.length < 2) {
    showBanner(dashboardAlert, "Team name must be at least 2 characters.");
    return;
  }

  createTeamBtn.disabled = true;
  try {
    const created = await apiFetch("/api/admin/teams", {
      method: "POST",
      body: JSON.stringify({ team_name: teamName }),
    });
    newTeamNameInput.value = "";
    lastCreatedCode = created.team_code;
    createdTeamCodeText.textContent = created.team_code;
    createdTeamBox.classList.remove("hidden");
    showBanner(
      dashboardSuccess,
      `Created team "${created.team_name}" with code ${created.team_code}.`
    );
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  } finally {
    createTeamBtn.disabled = false;
  }
});

copyCreatedCodeBtn.addEventListener("click", () => {
  if (lastCreatedCode) {
    copyText(lastCreatedCode, "Team Code");
  }
});

refreshBtn.addEventListener("click", () => loadDashboard(false));
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && currentUser) {
    loadDashboard(true);
  }
});
searchInput.addEventListener("input", renderPlayersTable);
exportCsvBtn.addEventListener("click", exportCsv);

cancelEditBtn.addEventListener("click", closeEditModal);
editModalBackdrop.addEventListener("click", (event) => {
  if (event.target === editModalBackdrop) closeEditModal();
});

editPlayerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!editingUid) return;

  try {
    await apiFetch(`/api/player/${encodeURIComponent(editingUid)}`, {
      method: "PUT",
      body: JSON.stringify({
        game_name: editGameName.value.trim(),
        real_name: editRealName.value.trim(),
        contact: editContact.value.trim(),
        status: editStatus.value,
      }),
    });
    closeEditModal();
    showBanner(dashboardSuccess, `Updated player ${editingUid}.`);
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
});

cancelAssignTeamBtn.addEventListener("click", closeAssignTeamModal);
assignTeamModalBackdrop.addEventListener("click", (event) => {
  if (event.target === assignTeamModalBackdrop) closeAssignTeamModal();
});

assignTeamForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!assigningPlayer) return;
  const destCode = assignTeamSelect.value;
  if (!destCode) return;

  try {
    if (assigningPlayer.team_code) {
      await apiFetch(
        `/api/admin/players/${encodeURIComponent(assigningPlayer.uid)}/team`,
        {
          method: "PUT",
          body: JSON.stringify({ team_code: destCode }),
        }
      );
    } else {
      await apiFetch(
        `/api/admin/teams/${encodeURIComponent(destCode)}/members`,
        {
          method: "POST",
          body: JSON.stringify({ uid: assigningPlayer.uid }),
        }
      );
    }
    closeAssignTeamModal();
    showBanner(dashboardSuccess, `Assigned player to team ${destCode}.`);
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
});

cancelEditTeamBtn.addEventListener("click", closeEditTeamModal);
editTeamModalBackdrop.addEventListener("click", (event) => {
  if (event.target === editTeamModalBackdrop) closeEditTeamModal();
});

editTeamForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!editingTeamCode) return;
  try {
    await apiFetch(`/api/admin/teams/${encodeURIComponent(editingTeamCode)}`, {
      method: "PUT",
      body: JSON.stringify({ team_name: editTeamNameInput.value.trim() }),
    });
    closeEditTeamModal();
    showBanner(dashboardSuccess, "Updated team name.");
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
});

closeTeamMembersBtn.addEventListener("click", closeTeamMembersModal);
teamMembersModalBackdrop.addEventListener("click", (event) => {
  if (event.target === teamMembersModalBackdrop) closeTeamMembersModal();
});

assignMemberInlineForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!viewingTeamCode) return;
  const uid = unassignedPlayerSelect.value;
  if (!uid) return;

  try {
    await apiFetch(
      `/api/admin/teams/${encodeURIComponent(viewingTeamCode)}/members`,
      {
        method: "POST",
        body: JSON.stringify({ uid }),
      }
    );
    showBanner(dashboardSuccess, `Assigned UID ${uid} to ${viewingTeamCode}.`);
    await loadDashboard(false);
  } catch (err) {
    showBanner(dashboardAlert, err.message);
  }
});

initAdmin();
