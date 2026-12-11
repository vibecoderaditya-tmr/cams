(() => {
  const playerStatusShell = document.getElementById("playerStatusShell");
  const statusTitle = document.getElementById("statusTitle");
  const statusMessage = document.getElementById("statusMessage");
  const playerErrorAlert = document.getElementById("playerErrorAlert");
  const backHomeBox = document.getElementById("backHomeBox");
  const playerUnlockForm = document.getElementById("playerUnlockForm");
  const unlockTeamCodeInput = document.getElementById("unlockTeamCode");
  const unlockBtn = document.getElementById("unlockBtn");

  const cameraStage = document.getElementById("cameraStage");
  const teamGrid = document.getElementById("teamGrid");
  const hudPlayerMeta = document.getElementById("hudPlayerMeta");
  const hudToast = document.getElementById("hudToast");

  const toggleCameraBtn = document.getElementById("toggleCameraBtn");
  const toggleMicBtn = document.getElementById("toggleMicBtn");
  const toggleSpeakerBtn = document.getElementById("toggleSpeakerBtn");
  const reconnectBtn = document.getElementById("reconnectBtn");
  const wakeLockBtn = document.getElementById("wakeLockBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");
  const leaveCameraBtn = document.getElementById("leaveCameraBtn");

  let selfUid = null;
  let selfIframe = null;
  let selfFeedUrl = null;
  let currentSlotSignature = "";
  const liveBadgeByUid = new Map();

  let cameraEnabled = true;
  let micEnabled = false;
  let speakerEnabled = false;
  let wakeLockSentinel = null;
  let toastTimer = null;
  let heartbeatTimer = null;
  let teamPollTimer = null;
  let isPollingTeam = false;

  function showLoadError(title, message, allowUnlock = false) {
    stopAllTimers();
    cameraStage.classList.add("hidden");
    playerStatusShell.classList.remove("hidden");
    statusTitle.textContent = title;
    statusMessage.textContent = allowUnlock
      ? "Enter your Team Code to verify your session or join a team."
      : "Unable to open team camera dashboard.";
    playerUnlockForm.classList.toggle("hidden", !allowUnlock);
    if (message) {
      playerErrorAlert.textContent = message;
      playerErrorAlert.classList.add("is-visible");
    } else {
      playerErrorAlert.textContent = "";
      playerErrorAlert.classList.remove("is-visible");
    }
    backHomeBox.classList.remove("hidden");
  }

  function showHudToast(message) {
    clearTimeout(toastTimer);
    hudToast.textContent = message;
    hudToast.classList.remove("hidden");
    toastTimer = setTimeout(() => {
      hudToast.classList.add("hidden");
    }, 2200);
  }

  function sendVdoCommand(payload) {
    if (!selfIframe || !selfIframe.contentWindow) return;
    selfIframe.contentWindow.postMessage(payload, "*");
  }

  function updateControlButtons() {
    toggleCameraBtn.textContent = cameraEnabled ? "Camera: On" : "Camera: Paused";
    toggleCameraBtn.className = cameraEnabled
      ? "hud-btn hud-btn--active"
      : "hud-btn hud-btn--muted";

    toggleMicBtn.textContent = micEnabled ? "Mic: Live" : "Mic: Muted";
    toggleMicBtn.className = micEnabled
      ? "hud-btn hud-btn--active"
      : "hud-btn hud-btn--muted";

    toggleSpeakerBtn.textContent = speakerEnabled ? "Speaker: On" : "Speaker: Muted";
    toggleSpeakerBtn.className = speakerEnabled
      ? "hud-btn hud-btn--active"
      : "hud-btn hud-btn--muted";
  }

  async function sendHeartbeat(active) {
    if (!selfUid) return;
    try {
      await fetch("/api/player/heartbeat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid: selfUid, active }),
        keepalive: !active,
      });
    } catch {
      // Ignore transient heartbeat errors
    }
  }

  function stopAllTimers() {
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
    if (teamPollTimer) {
      clearInterval(teamPollTimer);
      teamPollTimer = null;
    }
  }

  function startBackgroundSync() {
    stopAllTimers();
    sendHeartbeat(true);
    heartbeatTimer = setInterval(() => {
      sendHeartbeat(true);
    }, 10000);

    teamPollTimer = setInterval(() => {
      if (document.visibilityState === "visible") {
        refreshTeamStatus();
      }
    }, 3000);
  }

  function renderCameraGrid(data) {
    teamGrid.innerHTML = "";
    liveBadgeByUid.clear();
    selfIframe = null;
    selfFeedUrl = null;

    hudPlayerMeta.textContent = `${data.team_name} (${data.team_code}) · ${data.self_uid}`;
    document.title = `${data.team_name} (${data.team_code}) – TMR Esports`;

    const signatureParts = [];

    for (const slot of data.slots || []) {
      const card = document.createElement("div");

      if (slot.is_empty || !slot.uid) {
        signatureParts.push(`empty:${slot.slot_index}`);
        card.className = "cam-slot cam-slot--empty";

        const emptyTitle = document.createElement("div");
        emptyTitle.className = "cam-slot__empty-title";
        emptyTitle.textContent = "EMPTY SLOT";

        const emptySub = document.createElement("div");
        emptySub.className = "cam-slot__empty-sub";
        emptySub.textContent = `Slot ${slot.slot_index + 1} · Waiting for teammate`;

        card.append(emptyTitle, emptySub);
        teamGrid.appendChild(card);
        continue;
      }

      signatureParts.push(`${slot.uid}:${slot.is_self ? "self" : "view"}`);
      card.className = slot.is_self ? "cam-slot cam-slot--self" : "cam-slot";

      const iframe = document.createElement("iframe");
      iframe.className = "cam-slot__iframe";
      iframe.title = `${slot.game_name} (${slot.uid})`;
      iframe.allow = "camera *; microphone *; autoplay; display-capture; fullscreen";
      iframe.allowFullscreen = true;
      iframe.src = slot.feed_url;

      if (slot.is_self) {
        selfIframe = iframe;
        selfFeedUrl = slot.feed_url;
        iframe.addEventListener("load", () => {
          setTimeout(() => {
            sendVdoCommand({ speaker: speakerEnabled });
          }, 600);
        });
      }

      const header = document.createElement("div");
      header.className = "cam-slot__overlay";

      const identity = document.createElement("div");
      identity.className = "cam-slot__identity";

      if (slot.is_self) {
        const youBadge = document.createElement("span");
        youBadge.className = "you-badge";
        youBadge.textContent = "YOU";
        identity.appendChild(youBadge);
      }

      const nameEl = document.createElement("span");
      nameEl.className = "cam-slot__name";
      nameEl.textContent = slot.game_name || slot.uid;

      const uidEl = document.createElement("span");
      uidEl.className = "cam-slot__uid mono";
      uidEl.textContent = slot.uid;

      identity.append(nameEl, uidEl);

      const statusBadge = document.createElement("span");
      statusBadge.className = slot.is_active
        ? "live-pill live-pill--on"
        : "live-pill live-pill--off";
      statusBadge.textContent = slot.is_active ? "LIVE" : "OFFLINE";
      liveBadgeByUid.set(slot.uid, statusBadge);

      header.append(identity, statusBadge);
      card.append(iframe, header);
      teamGrid.appendChild(card);
    }

    currentSlotSignature = signatureParts.join("|");
  }

  async function loadTeamCameras() {
    const res = await fetch("/api/player/team/cameras");
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(
        typeof body.detail === "string"
          ? body.detail
          : `Failed to load team cameras (${res.status}).`
      );
    }
    renderCameraGrid(body);
  }

  async function refreshTeamStatus() {
    if (!selfUid || isPollingTeam) return;
    isPollingTeam = true;
    try {
      const res = await fetch("/api/player/team");
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 401 || res.status === 403 || res.status === 404) {
          showLoadError(
            "Team Access Updated",
            typeof body.detail === "string"
              ? body.detail
              : "Your team access is no longer active.",
            true
          );
        }
        return;
      }

      const members = body.members || [];
      const expectedParts = [];
      for (let i = 0; i < 4; i += 1) {
        if (i < members.length) {
          const m = members[i];
          expectedParts.push(`${m.uid}:${m.is_self ? "self" : "view"}`);
        } else {
          expectedParts.push(`empty:${i}`);
        }
      }
      const nextSignature = expectedParts.join("|");

      if (nextSignature !== currentSlotSignature) {
        await loadTeamCameras();
        return;
      }

      for (const member of members) {
        const badge = liveBadgeByUid.get(member.uid);
        if (badge) {
          badge.className = member.is_active
            ? "live-pill live-pill--on"
            : "live-pill live-pill--off";
          badge.textContent = member.is_active ? "LIVE" : "OFFLINE";
        }
      }
    } catch {
      // Ignore transient polling failures
    } finally {
      isPollingTeam = false;
    }
  }

  async function releaseWakeLock() {
    if (wakeLockSentinel) {
      try {
        await wakeLockSentinel.release();
      } catch {
        // Ignore release errors
      }
      wakeLockSentinel = null;
    }
    wakeLockBtn.textContent = "Keep Awake";
    wakeLockBtn.className = "hud-btn";
  }

  async function leaveCameraStage() {
    const confirmed = window.confirm(
      "Leave your team camera dashboard and return to the registration page?"
    );
    if (!confirmed) return;

    stopAllTimers();
    await sendHeartbeat(false);
    try {
      await fetch("/api/player/logout", { method: "POST" });
    } catch {
      // Ignore logout errors
    }

    await releaseWakeLock();
    if (document.fullscreenElement) {
      try {
        await document.exitFullscreen();
      } catch {
        // Ignore
      }
    }

    teamGrid.innerHTML = "";
    selfUid = null;
    window.location.assign("/");
  }

  toggleCameraBtn.addEventListener("click", () => {
    cameraEnabled = !cameraEnabled;
    sendVdoCommand({ camera: cameraEnabled });
    updateControlButtons();
    showHudToast(cameraEnabled ? "Camera resumed" : "Camera paused");
  });

  toggleMicBtn.addEventListener("click", () => {
    micEnabled = !micEnabled;
    sendVdoCommand({ mic: micEnabled });
    updateControlButtons();
    showHudToast(micEnabled ? "Microphone live" : "Microphone muted");
  });

  toggleSpeakerBtn.addEventListener("click", () => {
    speakerEnabled = !speakerEnabled;
    sendVdoCommand({ speaker: speakerEnabled });
    updateControlButtons();
    showHudToast(speakerEnabled ? "Speaker enabled" : "Speaker muted");
  });

  reconnectBtn.addEventListener("click", async () => {
    if (!selfIframe || !selfFeedUrl) return;
    cameraEnabled = true;
    micEnabled = false;
    speakerEnabled = false;
    updateControlButtons();
    await loadTeamCameras().catch(() => {
      selfIframe.src = selfFeedUrl;
    });
    showHudToast("Reconnecting your camera...");
  });

  wakeLockBtn.addEventListener("click", async () => {
    if (!("wakeLock" in navigator)) {
      showHudToast("Keep Awake not supported on this browser");
      return;
    }

    if (wakeLockSentinel) {
      await releaseWakeLock();
      showHudToast("Screen wake lock off");
      return;
    }

    try {
      wakeLockSentinel = await navigator.wakeLock.request("screen");
      wakeLockBtn.textContent = "Awake: On";
      wakeLockBtn.className = "hud-btn hud-btn--accent";
      showHudToast("Screen will stay awake");
      wakeLockSentinel.addEventListener("release", () => {
        wakeLockSentinel = null;
        wakeLockBtn.textContent = "Keep Awake";
        wakeLockBtn.className = "hud-btn";
      });
    } catch {
      showHudToast("Could not enable Keep Awake");
    }
  });

  fullscreenBtn.addEventListener("click", async () => {
    try {
      if (!document.fullscreenElement) {
        await cameraStage.requestFullscreen();
        fullscreenBtn.textContent = "Exit Fullscreen";
      } else {
        await document.exitFullscreen();
        fullscreenBtn.textContent = "Fullscreen";
      }
    } catch {
      showHudToast("Fullscreen blocked by browser");
    }
  });

  document.addEventListener("fullscreenchange", () => {
    fullscreenBtn.textContent = document.fullscreenElement
      ? "Exit Fullscreen"
      : "Fullscreen";
  });

  leaveCameraBtn.addEventListener("click", leaveCameraStage);

  window.addEventListener("pagehide", () => {
    if (!selfUid) return;
    const payload = JSON.stringify({ uid: selfUid, active: false });
    if (navigator.sendBeacon) {
      navigator.sendBeacon(
        "/api/player/heartbeat",
        new Blob([payload], { type: "application/json" })
      );
    }
  });

  unlockTeamCodeInput.addEventListener("input", () => {
    unlockTeamCodeInput.value = unlockTeamCodeInput.value.toUpperCase();
  });

  playerUnlockForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selfUid) return;

    const code = unlockTeamCodeInput.value.trim().toUpperCase();
    if (!/^[A-Z0-9]{4,16}$/.test(code)) {
      playerErrorAlert.textContent = "Enter a valid 4–16 character Team Code.";
      playerErrorAlert.classList.add("is-visible");
      return;
    }

    unlockBtn.disabled = true;
    unlockBtn.textContent = "Verifying...";
    playerErrorAlert.textContent = "";
    playerErrorAlert.classList.remove("is-visible");

    try {
      const signInRes = await fetch("/api/player/signin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid: selfUid, team_code: code }),
      });
      const signInBody = await signInRes.json().catch(() => ({}));
      if (!signInRes.ok) {
        const detail =
          typeof signInBody.detail === "string"
            ? signInBody.detail
            : `Sign in failed (${signInRes.status}).`;
        showLoadError(`Sign In – UID ${selfUid}`, detail, true);
        return;
      }

      await loadTeamCameras();
      updateControlButtons();
      playerStatusShell.classList.add("hidden");
      cameraStage.classList.remove("hidden");
      startBackgroundSync();
    } catch (err) {
      showLoadError(`Sign In – UID ${selfUid}`, err.message || "Unable to unlock cameras.", true);
    } finally {
      unlockBtn.disabled = false;
      unlockBtn.textContent = "Join Team & Open Cameras";
    }
  });

  async function initPlayerPage() {
    const match = window.location.pathname.match(/^\/player-([^/]+)\/?$/);
    const uid = match ? decodeURIComponent(match[1]).trim() : "";

    if (!/^[0-9]{6,15}$/.test(uid)) {
      showLoadError(
        "Invalid Player UID",
        "Free Fire UID in the page URL must be 6 to 15 numeric digits.",
        false
      );
      return;
    }

    selfUid = uid;

    try {
      const res = await fetch("/api/player/team/cameras");
      const body = await res.json().catch(() => ({}));

      if (res.ok && body.self_uid === uid) {
        renderCameraGrid(body);
        updateControlButtons();
        playerStatusShell.classList.add("hidden");
        cameraStage.classList.remove("hidden");
        startBackgroundSync();
        return;
      }

      const hint =
        res.status === 403 && typeof body.detail === "string"
          ? body.detail
          : "";
      showLoadError(`Sign In – UID ${uid}`, hint, true);
    } catch (err) {
      const reason = err?.message ? ` (${err.message})` : "";
      showLoadError(
        "Connection Error",
        `Unable to reach server${reason}. Please refresh and try again.`,
        true
      );
    }
  }

  initPlayerPage();
})();
