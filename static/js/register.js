(() => {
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

  const errorEls = {
    uid: document.getElementById("uidError"),
    signin_uid: document.getElementById("signinUidError"),
    game_name: document.getElementById("gameNameError"),
    team: document.getElementById("teamError"),
    real_name: document.getElementById("realNameError"),
    contact: document.getElementById("contactError"),
  };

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
      "Registering...",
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

  function redirectToPlayerPage(uid) {
    window.location.assign(`/player-${encodeURIComponent(uid)}`);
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

      redirectToPlayerPage(body.uid);
    } catch (err) {
      showAlert(
        `Unexpected error opening camera page: ${err?.message || "please try again."}`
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

      redirectToPlayerPage(body.uid);
    } catch (err) {
      showAlert(
        `Unexpected error opening camera page: ${err?.message || "please try again."}`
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

  refreshPlayerCount();
})();
