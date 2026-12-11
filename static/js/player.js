(() => {
  const playerStatusShell = document.getElementById("playerStatusShell");
  const statusTitle = document.getElementById("statusTitle");
  const statusMessage = document.getElementById("statusMessage");
  const playerErrorAlert = document.getElementById("playerErrorAlert");
  const backHomeBox = document.getElementById("backHomeBox");

  const cameraStage = document.getElementById("cameraStage");
  const vdoIframe = document.getElementById("vdoIframe");
  const hudPlayerMeta = document.getElementById("hudPlayerMeta");
  const hudToast = document.getElementById("hudToast");

  const toggleCameraBtn = document.getElementById("toggleCameraBtn");
  const toggleMicBtn = document.getElementById("toggleMicBtn");
  const toggleSpeakerBtn = document.getElementById("toggleSpeakerBtn");
  const reconnectBtn = document.getElementById("reconnectBtn");
  const wakeLockBtn = document.getElementById("wakeLockBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");
  const leaveCameraBtn = document.getElementById("leaveCameraBtn");

  let activeSession = null;
  let cameraEnabled = true;
  let micEnabled = false;
  let speakerEnabled = false;
  let wakeLockSentinel = null;
  let toastTimer = null;
  let heartbeatTimer = null;

  function showLoadError(title, message) {
    statusTitle.textContent = title;
    statusMessage.textContent = "Unable to open this camera session.";
    playerErrorAlert.textContent = message;
    playerErrorAlert.classList.add("is-visible");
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
    if (!vdoIframe.contentWindow) return;
    vdoIframe.contentWindow.postMessage(payload, "*");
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

  async function sendHeartbeat(uid, active) {
    if (!uid) return;
    try {
      await fetch("/api/player/heartbeat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid, active }),
        keepalive: !active,
      });
    } catch {
      // Ignore transient heartbeat errors
    }
  }

  function startHeartbeat(uid) {
    stopHeartbeat();
    sendHeartbeat(uid, true);
    heartbeatTimer = setInterval(() => {
      sendHeartbeat(uid, true);
    }, 10000);
  }

  function stopHeartbeat() {
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
  }

  function openCameraStage(session) {
    activeSession = session;
    cameraEnabled = true;
    micEnabled = false;
    speakerEnabled = false;

    document.title = `${session.game_name} (${session.uid}) – TMR Esports Camera`;
    hudPlayerMeta.textContent = `${session.game_name} · ${session.team} · ${session.uid}`;
    vdoIframe.src = session.push_url;

    updateControlButtons();
    playerStatusShell.classList.add("hidden");
    cameraStage.classList.remove("hidden");
    startHeartbeat(session.uid);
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
      "Leave your camera session and return to the registration page?"
    );
    if (!confirmed) return;

    stopHeartbeat();
    if (activeSession?.uid) {
      await sendHeartbeat(activeSession.uid, false);
    }

    await releaseWakeLock();
    if (document.fullscreenElement) {
      try {
        await document.exitFullscreen();
      } catch {
        // Ignore
      }
    }

    vdoIframe.src = "about:blank";
    activeSession = null;
    window.location.assign("/");
  }

  vdoIframe.addEventListener("load", () => {
    if (!activeSession || vdoIframe.src === "about:blank") return;
    setTimeout(() => {
      sendVdoCommand({ speaker: speakerEnabled });
    }, 600);
  });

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

  reconnectBtn.addEventListener("click", () => {
    if (!activeSession) return;
    cameraEnabled = true;
    micEnabled = false;
    speakerEnabled = false;
    updateControlButtons();
    vdoIframe.src = activeSession.push_url;
    showHudToast("Reconnecting camera...");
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
    if (!activeSession?.uid) return;
    const payload = JSON.stringify({ uid: activeSession.uid, active: false });
    if (navigator.sendBeacon) {
      navigator.sendBeacon(
        "/api/player/heartbeat",
        new Blob([payload], { type: "application/json" })
      );
    }
  });

  async function initPlayerPage() {
    const match = window.location.pathname.match(/^\/player-([^/]+)\/?$/);
    const uid = match ? decodeURIComponent(match[1]).trim() : "";

    if (!/^[0-9]{6,15}$/.test(uid)) {
      showLoadError(
        "Invalid Player UID",
        "Free Fire UID in the page URL must be 6 to 15 numeric digits."
      );
      return;
    }

    let response;
    try {
      response = await fetch("/api/player/signin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid }),
      });
    } catch (err) {
      const reason = err?.message ? ` (${err.message})` : "";
      showLoadError(
        "Connection Error",
        `Unable to reach server${reason}. Please refresh and try again.`
      );
      return;
    }

    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail =
        typeof body.detail === "string"
          ? body.detail
          : `Could not load player ${uid} (${response.status}).`;
      showLoadError("Player Session Unavailable", detail);
      return;
    }

    openCameraStage({
      uid: body.uid,
      game_name: body.game_name,
      team: body.team,
      push_url: body.push_url,
    });
  }

  initPlayerPage();
})();
