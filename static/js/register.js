(() => {
  const form = document.getElementById("registrationForm");
  const uidInput = document.getElementById("uid");
  const tournamentInput = document.getElementById("tournament_id");
  const gameNameInput = document.getElementById("game_name");
  const teamInput = document.getElementById("team");
  const realNameInput = document.getElementById("real_name");
  const contactInput = document.getElementById("contact");

  const submitBtn = document.getElementById("submitBtn");
  const submitBtnText = document.getElementById("submitBtnText");
  const formAlert = document.getElementById("formAlert");
  const slotBadge = document.getElementById("slotBadge");

  const redirectPanel = document.getElementById("redirectPanel");
  const successBanner = document.getElementById("successBanner");
  const redirectCountdown = document.getElementById("redirectCountdown");
  const manualPushLink = document.getElementById("manualPushLink");
  const copyPushBtn = document.getElementById("copyPushBtn");

  const errorEls = {
    uid: document.getElementById("uidError"),
    tournament_id: document.getElementById("tournamentError"),
    game_name: document.getElementById("gameNameError"),
    team: document.getElementById("teamError"),
    real_name: document.getElementById("realNameError"),
    contact: document.getElementById("contactError"),
  };

  let slotTimer = null;
  let lastPushUrl = "";
  let isTournamentFull = false;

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

    const tid = tournamentInput.value.trim().toUpperCase();
    if (!/^[A-Z0-9_-]{3,32}$/.test(tid)) {
      setFieldError(
        tournamentInput,
        "tournament_id",
        "Use 3–32 letters, numbers, '-' or '_'."
      );
      valid = false;
    } else {
      setFieldError(tournamentInput, "tournament_id", "");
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
    submitBtn.disabled = loading || isTournamentFull;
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
      submitBtnText.textContent = isTournamentFull
        ? "Tournament Full (48/48)"
        : "Register & Open Camera";
    }
  }

  async function refreshSlotStatus(rawTournamentId) {
    const tid = rawTournamentId.trim().toUpperCase();
    if (!/^[A-Z0-9_-]{3,32}$/.test(tid)) {
      slotBadge.className = "slot-pill slot-pill--neutral";
      slotBadge.textContent = "Enter Tournament ID";
      isTournamentFull = false;
      setLoading(false);
      return;
    }

    try {
      const res = await fetch(`/api/tournaments/${encodeURIComponent(tid)}/status`);
      if (!res.ok) throw new Error("Unable to fetch slot status");
      const data = await res.json();
      isTournamentFull = Boolean(data.is_full);
      if (isTournamentFull) {
        slotBadge.className = "slot-pill slot-pill--full";
        slotBadge.textContent = `FULL (${data.registered_count}/${data.max_players})`;
      } else {
        slotBadge.className = "slot-pill";
        slotBadge.textContent = `${data.slots_available} / ${data.max_players} Slots Available`;
      }
      setLoading(false);
    } catch {
      slotBadge.className = "slot-pill slot-pill--neutral";
      slotBadge.textContent = "Slots status unavailable";
    }
  }

  function scheduleSlotCheck() {
    clearTimeout(slotTimer);
    slotTimer = setTimeout(() => {
      refreshSlotStatus(tournamentInput.value);
    }, 300);
  }

  async function initPage() {
    const params = new URLSearchParams(window.location.search);
    const urlTournament = params.get("tournament");

    try {
      const res = await fetch("/api/config");
      if (res.ok) {
        const cfg = await res.json();
        tournamentInput.value = (
          urlTournament ||
          cfg.default_tournament_id ||
          "TMR2026"
        )
          .trim()
          .toUpperCase();
      } else {
        tournamentInput.value = (urlTournament || "TMR2026").trim().toUpperCase();
      }
    } catch {
      tournamentInput.value = (urlTournament || "TMR2026").trim().toUpperCase();
    }

    refreshSlotStatus(tournamentInput.value);
  }

  tournamentInput.addEventListener("input", () => {
    tournamentInput.value = tournamentInput.value.toUpperCase();
    scheduleSlotCheck();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearAlert();

    if (!validateFields()) {
      return;
    }

    setLoading(true);

    const payload = {
      uid: uidInput.value.trim(),
      tournament_id: tournamentInput.value.trim().toUpperCase(),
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
        await refreshSlotStatus(payload.tournament_id);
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
    try {
      await navigator.clipboard.writeText(lastPushUrl);
      copyPushBtn.textContent = "Copied!";
      setTimeout(() => {
        copyPushBtn.textContent = "Copy Push Link";
      }, 1800);
    } catch {
      showAlert("Could not copy automatically. Use the 'Open Camera Now' button.");
    }
  });

  initPage();
})();
