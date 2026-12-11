(() => {
  const form = document.getElementById("registrationForm");
  const uidInput = document.getElementById("uid");
  const gameNameInput = document.getElementById("game_name");
  const teamInput = document.getElementById("team");
  const realNameInput = document.getElementById("real_name");
  const contactInput = document.getElementById("contact");

  const submitBtn = document.getElementById("submitBtn");
  const submitBtnText = document.getElementById("submitBtnText");
  const formAlert = document.getElementById("formAlert");
  const countBadge = document.getElementById("countBadge");

  const redirectPanel = document.getElementById("redirectPanel");
  const successBanner = document.getElementById("successBanner");
  const redirectCountdown = document.getElementById("redirectCountdown");
  const manualPushLink = document.getElementById("manualPushLink");
  const copyPushBtn = document.getElementById("copyPushBtn");

  const errorEls = {
    uid: document.getElementById("uidError"),
    game_name: document.getElementById("gameNameError"),
    team: document.getElementById("teamError"),
    real_name: document.getElementById("realNameError"),
    contact: document.getElementById("contactError"),
  };

  let lastPushUrl = "";

  function showAlert(message) {
    formAlert.textContent = message;
    formAlert.classList.add("is-visible");
  }

  function clearAlert() {
    formAlert.textContent = "";
    formAlert.classList.remove("is-visible");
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

  function setLoading(loading) {
    submitBtn.disabled = loading;
    if (loading) {
      submitBtnText.innerHTML = "";
      const spinner = document.createElement("span");
      spinner.className = "spinner";
      const label = document.createElement("span");
      label.textContent = "Registering...";
      submitBtnText.style.display = "inline-flex";
      submitBtnText.style.alignItems = "center";
      submitBtnText.style.gap = "8px";
      submitBtnText.appendChild(spinner);
      submitBtnText.appendChild(label);
    } else {
      submitBtnText.textContent = "Register & Open Camera";
    }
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

    try {
      const response = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const body = await response.json().catch(() => ({}));

      if (!response.ok) {
        const detail =
          typeof body.detail === "string"
            ? body.detail
            : Array.isArray(body.detail) && body.detail[0]?.msg
              ? body.detail[0].msg
              : "Registration failed. Please check your details and try again.";
        showAlert(detail);
        await refreshPlayerCount();
        return;
      }

      lastPushUrl = body.push_url;
      manualPushLink.href = lastPushUrl;
      successBanner.textContent = `Registered ${body.game_name} (${body.team}) – UID ${body.uid}.`;

      form.classList.add("hidden");
      redirectPanel.classList.remove("hidden");

      let secondsLeft = 2;
      redirectCountdown.textContent = `Redirecting to your VDO.Ninja camera page in ${secondsLeft}s...`;
      const timer = setInterval(() => {
        secondsLeft -= 1;
        if (secondsLeft <= 0) {
          clearInterval(timer);
          redirectCountdown.textContent = "Opening VDO.Ninja camera page...";
          window.location.assign(lastPushUrl);
        } else {
          redirectCountdown.textContent = `Redirecting to your VDO.Ninja camera page in ${secondsLeft}s...`;
        }
      }, 1000);
    } catch {
      showAlert("Network error while connecting to registration server. Please try again.");
    } finally {
      setLoading(false);
    }
  });

  copyPushBtn.addEventListener("click", async () => {
    if (!lastPushUrl) return;
    const copied = await window.tmrCopyToClipboard(lastPushUrl);
    if (copied) {
      copyPushBtn.textContent = "Copied!";
      setTimeout(() => {
        copyPushBtn.textContent = "Copy Push Link";
      }, 1800);
    }
  });

  refreshPlayerCount();
})();
