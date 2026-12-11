(() => {
  const SESSION_KEY = "tmr_active_cam_session";

  const registrationShell = document.getElementById("registrationShell");
  const tabRegister = document.getElementById("tabRegister");
  const tabSignIn = document.getElementById("tabSignIn");
  const form = document.getElementById("registrationForm");
  const signInForm = document.getElementById("signInForm");
  const uidInput = document.getElementById("uid");
  const signinUidInput = document.getElementById("signinUid");
  const gameNameInput = document.getElementById("game_name");
  const teamInput = document.getElementById("team");
  const realNameInput = document.getElementById("real_name");
  const contactInput = document.getElementById("contact");

  const submitBtn = document.getElementById("submitBtn");
  const submitBtnText = document.getElementById("submitBtnText");
  const signInBtn = document.getElementById("signInBtn");
  const signInBtnText = document.getElementById("signInBtnText");
  const formAlert = document.getElementById("formAlert");
  const duplicateSignInBox = document.getElementById("duplicateSignInBox");
  const duplicateSignInBtn = document.getElementById("duplicateSignInBtn");
  const countBadge = document.getElementById("countBadge");

  const cameraStage = document.getElementById("cameraStage");
  const vdoIframe = document.getElementById("vdoIframe");
  const cameraOverlay = document.getElementById("cameraOverlay");
  const showHudBtn = document.getElementById("showHudBtn");
  const hideHudBtn = document.getElementById("hideHudBtn");

  const hudPlayerName = document.getElementById("hudPlayerName");
  const hudPlayerMeta = document.getElementById("hudPlayerMeta");
  const hudLiveBadge = document.getElementById("hudLiveBadge");
  const hudToast = document.getElementById("hudToast");

  const copyPushBtn = document.getElementById("copyPushBtn");
  const openDirectLink = document.getElementById("openDirectLink");
  const leaveCameraBtn = document.getElementById("leaveCameraBtn");

  const toggleCameraBtn = document.getElementById("toggleCameraBtn");
  const toggleMicBtn = document.getElementById("toggleMicBtn");
  const toggleSpeakerBtn = document.getElementById("toggleSpeakerBtn");
  const reconnectBtn = document.getElementById("reconnectBtn");
  const wakeLockBtn = document.getElementById("wakeLockBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");

  const errorEls = {
    uid: document.getElementById("uidError"),
    signin_uid: document.getElementById("signinUidError"),
    game_name: document.getElementById("gameNameError"),
    team: document.getElementById("teamError"),
    real_name: document.getElementById("realNameError"),
    contact: document.getElementById("contactError"),
  };

  let activeSession = null;
  let cameraEnabled = true;
  let micEnabled = false;
  let speakerEnabled = false;
  let wakeLockSentinel = null;
  let toastTimer = null;

  function showAlert(message, showDuplicateShortcut = false) {
    formAlert.textContent = message;
    formAlert.classList.add("is-visible");
    if (showDuplicateShortcut) {
      duplicateSignInBox.classList.remove("hidden");
    } else {
      duplicateSignInBox.classList.add("hidden");
    }
  }

  function clearAlert() {
    formAlert.textContent = "";
    formAlert.classList.remove("is-visible");
    duplicateSignInBox.classList.add("hidden");
  }

  function setAuthMode(mode) {
    clearAlert();
    const isSignIn = mode === "signin";
    tabRegister.classList.toggle("is-active", !isSignIn);
    tabRegister.setAttribute("aria-selected", String(!isSignIn));
    tabSignIn.classList.toggle("is-active", isSignIn);
    tabSignIn.setAttribute("aria-selected", String(isSignIn));

    form.classList.toggle("hidden", isSignIn);
    signInForm.classList.toggle("hidden", !isSignIn);
    if (isSignIn && !signinUidInput.value.trim() && uidInput.value.trim()) {
      signinUidInput.value = uidInput.value.trim();
    }
  }

  function showHudToast(message) {
    clearTimeout(toastTimer);
    hudToast.textContent = message;
    hudToast.classList.remove("hidden");
    toastTimer = setTimeout(() => {
      hudToast.classList.add("hidden");
    }, 2200);
  }

  function setFieldError(input, key, message) {
    if (errorEls[key]) {
      errorEls[key].textContent = message || "";
    }
    if (message) {
      input.classList.add("is-invalid");
    } else {
      input.classList.remove("is-invalid");
    }
  }

  function validateFields() {
    let valid = true;

    const uid = uidInput.value.trim();
    if (!/^[0-9]{6,15}$/.test(uid)) {
      setFieldError(uidInput, "uid", "UID must be 6 to 15 numeric digits.");
      valid = false;
    } else {
      setFieldError(uidInput, "uid", "");
    }

    const gameName = gameNameInput.value.trim();
    if (gameName.length < 2 || gameName.length > 32) {
      setFieldError(gameNameInput, "game_name", "In-game name must be 2–32 characters.");
      valid = false;
    } else {
      setFieldError(gameNameInput, "game_name", "");
    }

    const team = teamInput.value.trim();
    if (team.length < 2 || team.length > 32) {
      setFieldError(teamInput, "team", "Team name must be 2–32 characters.");
      valid = false;
    } else {
      setFieldError(teamInput, "team", "");
    }

    if (realNameInput.value.trim().length > 64) {
      setFieldError(realNameInput, "real_name", "Max 64 characters.");
      valid = false;
    } else {
      setFieldError(realNameInput, "real_name", "");
    }

    if (contactInput.value.trim().length > 64) {
      setFieldError(contactInput, "contact", "Max 64 characters.");
      valid = false;
    } else {
      setFieldError(contactInput, "contact", "");
    }

    return valid;
  }

  function setButtonLoading(btn, textEl, idleLabel, loadingLabel, loading) {
    btn.disabled = loading;
    if (loading) {
      textEl.innerHTML = "";
      const spinner = document.createElement("span");
      spinner.className = "spinner";
      const label = document.createElement("span");
      label.textContent = loadingLabel;
      textEl.style.display = "inline-flex";
      textEl.style.alignItems = "center";
      textEl.style.gap = "8px";
      textEl.appendChild(spinner);
      textEl.appendChild(label);
    } else {
      textEl.textContent = idleLabel;
    }
  }

  function setLoading(loading) {
    setButtonLoading(
      submitBtn,
      submitBtnText,
      "Register & Start Camera",
      "Starting Camera...",
      loading
    );
  }

  function setSignInLoading(loading) {
    setButtonLoading(
      signInBtn,
      signInBtnText,
      "Sign In & Open Camera",
      "Signing In...",
      loading
    );
  }

  async function refreshPlayerCount() {
    try {
      const res = await fetch("/api/players/count");
      if (!res.ok) throw new Error("Unable to fetch count");
      const data = await res.json();
      const count = Number(data.registered_count || 0);
      countBadge.className = "slot-pill";
      countBadge.textContent = `${count} Registered`;
    } catch {
      countBadge.className = "slot-pill slot-pill--neutral";
      countBadge.textContent = "Live Registration";
    }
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

    hudLiveBadge.textContent = cameraEnabled ? "Camera On" : "Camera Paused";
    hudLiveBadge.className = cameraEnabled ? "slot-pill" : "slot-pill slot-pill--full";
  }

  function openCameraStage(session) {
    activeSession = session;
    cameraEnabled = true;
    micEnabled = false;
    speakerEnabled = false;

    hudPlayerName.textContent = `${session.game_name} · ${session.team}`;
    hudPlayerMeta.textContent = `UID: ${session.uid}`;
    openDirectLink.href = session.push_url;
    vdoIframe.src = session.push_url;

    updateControlButtons();
    registrationShell.classList.add("hidden");
    cameraStage.classList.remove("hidden");
    cameraOverlay.classList.remove("hidden");
    showHudBtn.classList.add("hidden");

    try {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
    } catch {
      // Ignore storage failures in restricted browsing modes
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
      "Leave your camera session and return to the registration form?"
    );
    if (!confirmed) return;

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
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // Ignore
    }

    cameraStage.classList.add("hidden");
    registrationShell.classList.remove("hidden");
    refreshPlayerCount();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearAlert();

    if (!validateFields()) {
      return;
    }

    setLoading(true);

    const payload = {
      uid: uidInput.value.trim(),
      game_name: gameNameInput.value.trim(),
      team: teamInput.value.trim(),
      real_name: realNameInput.value.trim(),
      contact: contactInput.value.trim(),
    };

    let response;
    try {
      response = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (err) {
      const reason = err?.message ? ` (${err.message})` : "";
      showAlert(
        `Unable to reach registration server${reason}. Check your connection or refresh the page.`
      );
      setLoading(false);
      return;
    }

    try {
      const body = await response.json().catch(() => ({}));

      if (!response.ok) {
        const detail =
          typeof body.detail === "string"
            ? body.detail
            : Array.isArray(body.detail) && body.detail[0]?.msg
              ? body.detail[0].msg
              : `Registration failed (${response.status}). Please check your details and try again.`;
        showAlert(detail, response.status === 409);
        await refreshPlayerCount();
        return;
      }

      openCameraStage({
        uid: body.uid,
        game_name: body.game_name,
        team: body.team,
        push_url: body.push_url,
      });
    } catch (err) {
      showAlert(
        `Unexpected error starting camera view: ${err?.message || "please hard-refresh (Ctrl+Shift+R) and try again."}`
      );
    } finally {
      setLoading(false);
    }
  });

  async function performSignIn(uidValue) {
    clearAlert();
    const cleanedUid = uidValue.trim();
    if (!/^[0-9]{6,15}$/.test(cleanedUid)) {
      setFieldError(signinUidInput, "signin_uid", "UID must be 6 to 15 numeric digits.");
      return;
    }
    setFieldError(signinUidInput, "signin_uid", "");
    setSignInLoading(true);

    let response;
    try {
      response = await fetch("/api/player/signin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ uid: cleanedUid }),
      });
    } catch (err) {
      const reason = err?.message ? ` (${err.message})` : "";
      showAlert(
        `Unable to reach registration server${reason}. Check your connection or refresh the page.`
      );
      setSignInLoading(false);
      return;
    }

    try {
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail =
          typeof body.detail === "string"
            ? body.detail
            : Array.isArray(body.detail) && body.detail[0]?.msg
              ? body.detail[0].msg
              : `Sign in failed (${response.status}).`;
        showAlert(detail);
        return;
      }

      openCameraStage({
        uid: body.uid,
        game_name: body.game_name,
        team: body.team,
        push_url: body.push_url,
      });
    } catch (err) {
      showAlert(
        `Unexpected error starting camera view: ${err?.message || "please hard-refresh (Ctrl+Shift+R) and try again."}`
      );
    } finally {
      setSignInLoading(false);
    }
  }

  tabRegister.addEventListener("click", () => setAuthMode("register"));
  tabSignIn.addEventListener("click", () => setAuthMode("signin"));

  signInForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    await performSignIn(signinUidInput.value);
  });

  duplicateSignInBtn.addEventListener("click", async () => {
    const uid = uidInput.value.trim();
    setAuthMode("signin");
    signinUidInput.value = uid;
    await performSignIn(uid);
  });

  vdoIframe.addEventListener("load", () => {
    if (!activeSession || vdoIframe.src === "about:blank") return;
    // Sync initial muted speaker state cleanly once VDO.Ninja initializes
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

  copyPushBtn.addEventListener("click", async () => {
    if (!activeSession?.push_url) return;
    const copied = await window.tmrCopyToClipboard(activeSession.push_url);
    if (copied) {
      showHudToast("Push link copied");
    }
  });

  hideHudBtn.addEventListener("click", () => {
    cameraOverlay.classList.add("hidden");
    showHudBtn.classList.remove("hidden");
  });

  showHudBtn.addEventListener("click", () => {
    cameraOverlay.classList.remove("hidden");
    showHudBtn.classList.add("hidden");
  });

  leaveCameraBtn.addEventListener("click", leaveCameraStage);

  try {
    const saved = sessionStorage.getItem(SESSION_KEY);
    if (saved) {
      const parsed = JSON.parse(saved);
      if (parsed && parsed.push_url && parsed.uid) {
        openCameraStage(parsed);
        return;
      }
    }
  } catch {
    // Ignore invalid session data
  }

  refreshPlayerCount();
})();
