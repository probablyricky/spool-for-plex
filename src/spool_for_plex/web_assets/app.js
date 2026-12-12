if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

(() => {
  const $ = (id) => document.getElementById(id);
  const els = {
    connection: $("connection"),
    idle: $("idle"),
    recentSection: $("recent-section"),
    recentList: $("recent-list"),
    stage: $("stage"),
    heroImage: $("hero-image"),
    artFallback: $("art-fallback"),
    stateLabel: $("state-label"),
    title: $("title"),
    subtitle: $("subtitle"),
    progressCard: $("progress-card"),
    position: $("position"),
    remaining: $("remaining"),
    progressBar: $("progress-bar"),
    actionsSection: $("actions-section"),
    askSection: $("ask-section"),
    askForm: $("ask-form"),
    askInput: $("ask-input"),
    answerPanel: $("answer-panel"),
    answerKind: $("answer-kind"),
    answerText: $("answer-text"),
    focusCard: $("focus-card"),
    focusEyebrow: $("focus-eyebrow"),
    focusTitle: $("focus-title"),
    focusBody: $("focus-body"),
    timelineSection: $("timeline-section"),
    timelineList: $("timeline-list"),
    castSection: $("cast-section"),
    cast: $("cast"),
    factsSection: $("facts-section"),
    facts: $("facts"),
    links: $("links"),
    toast: $("toast"),
  };


  const exportLink = $("export-link");
  const initialToken = new URLSearchParams(window.location.search).get("k");
  if (initialToken) {
    window.localStorage.setItem("spool_access_token", initialToken);
    window.history.replaceState({}, document.title, window.location.pathname);
  }

  function accessToken() {
    return window.localStorage.getItem("spool_access_token") || "";
  }

  function authedUrl(url) {
    const token = accessToken();
    if (!token || !url || !url.startsWith("/") || url.includes("k=")) return url;
    return `${url}${url.includes("?") ? "&" : "?"}k=${encodeURIComponent(token)}`;
  }

  if (exportLink) exportLink.href = authedUrl(exportLink.getAttribute("href") || "/api/export/letterboxd.csv");

  let latest = null;
  let latestPerf = 0;
  let staticSignature = "";
  let focusIndex = 0;
  let focusTimer = null;
  let toastTimer = null;
  let activePlaybackKey = null;

  function formatMs(ms) {
    const total = Math.max(0, Math.floor(ms / 1000));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    if (hours) return `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
  }

  function serverNow() {
    if (!latest) return 0;
    return latest.server_time + ((performance.now() - latestPerf) / 1000);
  }

  function estimatedOffset(playback) {
    if (!playback) return 0;
    if (playback.state !== "playing") return playback.view_offset_ms || 0;
    const elapsed = Math.max(0, serverNow() - (playback.observed_at || serverNow())) * 1000;
    const estimated = (playback.view_offset_ms || 0) + elapsed;
    return playback.duration_ms ? Math.min(estimated, playback.duration_ms) : estimated;
  }

  function setConnection(text, mode) {
    els.connection.lastChild.textContent = text;
    els.connection.classList.toggle("live", mode === "live");
    els.connection.classList.toggle("offline", mode === "offline");
  }

  function clearChildren(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function initials(name) {
    return String(name || "PC")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("") || "PC";
  }

  function avatarFallback(name) {
    const fallback = document.createElement("div");
    fallback.className = "cast-fallback";
    fallback.textContent = initials(name);
    const seed = Array.from(String(name || "PC")).reduce((total, char) => total + char.charCodeAt(0), 0);
    const hue = seed % 360;
    fallback.style.background = `linear-gradient(145deg, hsl(${hue} 42% 30%), hsl(${(hue + 42) % 360} 48% 13%))`;
    return fallback;
  }

  const idleDefaults = {
    eyebrow: els.idle.querySelector(".eyebrow")?.textContent || "Standing by",
    title: els.idle.querySelector("h1")?.textContent || "Nothing playing",
    body: els.idle.querySelector("p:not(.eyebrow)")?.textContent || "",
  };

  function showLocked() {
    hidePlaybackSections();
    els.recentSection.classList.add("hidden");
    const eyebrow = els.idle.querySelector(".eyebrow");
    const title = els.idle.querySelector("h1");
    const body = els.idle.querySelector("p:not(.eyebrow)");
    if (eyebrow) eyebrow.textContent = "Private link needed";
    if (title) title.textContent = "Spoolie is locked";
    if (body) body.textContent = "Open the private link written to WEB_URL.txt on the computer running Spoolie. After the first secure visit, this installed app remembers access locally.";
    els.idle.classList.remove("hidden");
  }

  function restoreIdleCopy() {
    const eyebrow = els.idle.querySelector(".eyebrow");
    const title = els.idle.querySelector("h1");
    const body = els.idle.querySelector("p:not(.eyebrow)");
    if (eyebrow) eyebrow.textContent = idleDefaults.eyebrow;
    if (title) title.textContent = idleDefaults.title;
    if (body) body.textContent = idleDefaults.body;
  }

  function hidePlaybackSections() {
    [
      els.stage,
      els.progressCard,
      els.actionsSection,
      els.askSection,
      els.focusCard,
      els.timelineSection,
      els.castSection,
      els.factsSection,
    ].forEach((node) => node.classList.add("hidden"));
  }

  function renderStatic(payload) {
    const playback = payload.playback;
    const display = payload.display || {};
    document.body.dataset.playbackState = playback ? playback.state : "idle";
    restoreIdleCopy();

    if (!playback) {
      els.idle.classList.remove("hidden");
      hidePlaybackSections();
      renderRecent(display.watch_journal || []);
      return;
    }

    els.idle.classList.add("hidden");
    els.recentSection.classList.add("hidden");
    els.stage.classList.remove("hidden");
    els.progressCard.classList.remove("hidden");
    els.actionsSection.classList.remove("hidden");
    els.askSection.classList.remove("hidden");

    const artUrl = playback.state === "paused"
      ? (display.poster_art || display.hero_art)
      : (display.hero_art || display.poster_art);

    if (artUrl) {
      els.heroImage.src = authedUrl(artUrl);
      els.heroImage.alt = `${playback.display_title || playback.title || "Plex"} artwork`;
      els.artFallback.classList.add("hidden");
      els.heroImage.onerror = () => {
        els.heroImage.removeAttribute("src");
        els.artFallback.classList.remove("hidden");
      };
    } else {
      els.heroImage.removeAttribute("src");
      els.artFallback.classList.remove("hidden");
    }
    els.artFallback.textContent = initials(playback.display_title || playback.title);

    els.stateLabel.textContent = playback.state === "paused" ? "Paused" : "Now playing";
    els.title.textContent = playback.display_title || playback.title || "Unknown title";

    const subtitleParts = [];
    if (playback.media_type === "episode") {
      if (playback.show_title) subtitleParts.push(playback.show_title);
      if (playback.season_number && playback.episode_number) {
        subtitleParts.push(`S${String(playback.season_number).padStart(2, "0")}E${String(playback.episode_number).padStart(2, "0")}`);
      }
      if (playback.title && playback.title !== playback.show_title) subtitleParts.push(playback.title);
    } else {
      if (playback.year) subtitleParts.push(String(playback.year));
      if (playback.content_rating) subtitleParts.push(playback.content_rating);
    }
    if (playback.player_title) subtitleParts.push(playback.player_title);
    els.subtitle.textContent = subtitleParts.join("  ·  ");

    renderFocus(display.engagement_cards || []);
    renderBookmarks(display.bookmarks || []);
    renderCast(display.cast || []);
    renderFacts(display.facts || [], display.links || {});
  }

  function renderFocus(cards) {
    if (!cards.length) {
      els.focusCard.classList.add("hidden");
      return;
    }
    const card = cards[focusIndex % cards.length];
    els.focusEyebrow.textContent = card.eyebrow || "Now in context";
    els.focusTitle.textContent = card.title || "";
    els.focusBody.textContent = card.body || "";
    els.focusCard.classList.remove("hidden");
  }

  function playbackRotationSeed() {
    return Array.from(activePlaybackKey || "plex").reduce((total, char) => total + char.charCodeAt(0), 0);
  }

  function resetFocusRotation(cards) {
    if (focusTimer) window.clearInterval(focusTimer);
    focusIndex = cards.length
      ? (Math.floor(Date.now() / 8000) + playbackRotationSeed()) % cards.length
      : 0;
    renderFocus(cards);
    if (cards.length > 1) {
      focusTimer = window.setInterval(() => {
        focusIndex += 1;
        if (latest && latest.display) renderFocus(latest.display.engagement_cards || []);
      }, 8000);
    }
  }

  function renderBookmarks(bookmarks) {
    clearChildren(els.timelineList);
    if (!bookmarks.length) {
      els.timelineSection.classList.add("hidden");
      return;
    }
    bookmarks.forEach((bookmark) => {
      const row = document.createElement("div");
      row.className = "timeline-item";

      const time = document.createElement("div");
      time.className = "timeline-time";
      time.textContent = bookmark.time_label || bookmark.position_label || bookmark.time || "—";
      row.appendChild(time);

      const copy = document.createElement("div");
      if (bookmark.reaction_label) {
        const reaction = document.createElement("div");
        reaction.className = "timeline-reaction";
        reaction.textContent = bookmark.reaction_label;
        copy.appendChild(reaction);
      }
      const title = document.createElement("div");
      title.className = "timeline-title";
      title.textContent = bookmark.title || bookmark.label || "Marked moment";
      copy.appendChild(title);
      if (bookmark.note) {
        const note = document.createElement("div");
        note.className = "timeline-note";
        note.textContent = bookmark.note;
        copy.appendChild(note);
      }
      row.appendChild(copy);
      els.timelineList.appendChild(row);
    });
    els.timelineSection.classList.remove("hidden");
  }

  function renderRecent(items) {
    clearChildren(els.recentList);
    if (!items.length) {
      els.recentSection.classList.add("hidden");
      return;
    }
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "recent-item";

      const event = document.createElement("div");
      event.className = "recent-event";
      event.textContent = String(item.event || "event").replace(/^media_/, "").replace(/_/g, " ");
      row.appendChild(event);

      const copy = document.createElement("div");
      const title = document.createElement("div");
      title.className = "recent-title";
      title.textContent = item.title || "Unknown title";
      copy.appendChild(title);

      const meta = document.createElement("div");
      meta.className = "recent-meta";
      const parts = [];
      if (item.time_label) parts.push(`at ${item.time_label}`);
      if (item.player_title) parts.push(item.player_title);
      meta.textContent = parts.join(" · ");
      copy.appendChild(meta);
      row.appendChild(copy);
      els.recentList.appendChild(row);
    });
    els.recentSection.classList.remove("hidden");
  }

  function renderCast(cast) {
    clearChildren(els.cast);
    if (!cast.length) {
      els.castSection.classList.add("hidden");
      return;
    }
    cast.forEach((person) => {
      const item = document.createElement("div");
      item.className = "cast-person";

      if (person.image) {
        const img = document.createElement("img");
        img.className = "cast-image";
        img.src = authedUrl(person.image);
        img.alt = "";
        img.loading = "lazy";
        img.onerror = () => {
          img.replaceWith(avatarFallback(person.actor));
        };
        item.appendChild(img);
      } else {
        item.appendChild(avatarFallback(person.actor));
      }

      const actor = document.createElement("div");
      actor.className = "cast-name";
      actor.textContent = person.actor || "";
      item.appendChild(actor);

      const character = document.createElement("div");
      character.className = "cast-character";
      character.textContent = person.character || "";
      item.appendChild(character);

      const lookup = document.createElement("button");
      lookup.type = "button";
      lookup.className = "cast-library-link";
      lookup.textContent = "In your library";
      lookup.addEventListener("click", async () => {
        lookup.disabled = true;
        els.answerKind.textContent = "Searching your local library";
        els.answerText.textContent = "…";
        els.answerPanel.classList.remove("hidden");
        try {
          await postCompanionAction("actor_lookup", { actor: person.actor || "" });
        } finally {
          lookup.disabled = false;
        }
      });
      item.appendChild(lookup);

      els.cast.appendChild(item);
    });
    els.castSection.classList.remove("hidden");
  }

  function renderFacts(facts, links) {
    clearChildren(els.facts);
    clearChildren(els.links);
    if (!facts.length && !Object.keys(links).length) {
      els.factsSection.classList.add("hidden");
      return;
    }
    facts.forEach((fact) => {
      const row = document.createElement("div");
      row.className = "fact";
      const label = document.createElement("span");
      label.className = "fact-label";
      label.textContent = fact.label || "";
      const value = document.createElement("span");
      value.className = "fact-value";
      value.textContent = fact.value || "";
      row.appendChild(label);
      row.appendChild(value);
      els.facts.appendChild(row);
    });
    Object.entries(links).forEach(([label, url]) => {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noreferrer";
      link.textContent = label;
      els.links.appendChild(link);
    });
    els.factsSection.classList.remove("hidden");
  }

  function renderProgress() {
    if (!latest || !latest.playback) return;
    const playback = latest.playback;
    const offset = estimatedOffset(playback);
    const duration = playback.duration_ms || 0;
    const percent = duration ? Math.min(100, Math.max(0, (offset / duration) * 100)) : 0;
    els.progressBar.style.width = `${percent}%`;
    els.position.textContent = duration ? `${formatMs(offset)} of ${formatMs(duration)}` : formatMs(offset);
    const remaining = Math.max(0, duration - offset);
    els.remaining.textContent = duration ? `${formatMs(remaining)} left` : "";
  }

  function signatureFor(payload) {
    const playback = payload.playback;
    const display = payload.display || {};
    if (!playback) return JSON.stringify(["idle", display.watch_journal || []]);
    return JSON.stringify([
      playback.rating_key,
      playback.state,
      playback.display_title,
      playback.title,
      playback.show_title,
      playback.content_rating,
      playback.player_title,
      display.hero_art,
      display.poster_art,
      display.bookmarks,
      display.cast,
      display.facts,
      display.links,
      (display.engagement_cards || []).map((card) => [card.eyebrow, card.title]),
    ]);
  }

  function hideAnswer() {
    els.answerText.textContent = "";
    els.answerPanel.classList.add("hidden");
  }

  function render(payload) {
    const playbackKey = payload.playback && payload.playback.rating_key != null
      ? String(payload.playback.rating_key)
      : null;
    if (playbackKey !== activePlaybackKey) {
      activePlaybackKey = playbackKey;
      hideAnswer();
    }
    const signature = signatureFor(payload);
    if (signature !== staticSignature) {
      staticSignature = signature;
      renderStatic(payload);
      resetFocusRotation((payload.display || {}).engagement_cards || []);
    }
    renderProgress();
  }

  function showAnswer(answer, kind) {
    els.answerText.textContent = answer;
    els.answerKind.textContent = kind === "deep" ? "Detailed companion answer" : "Fast spoiler-safe answer";
    els.answerPanel.classList.remove("hidden");
  }

  function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.remove("hidden");
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => els.toast.classList.add("hidden"), 3400);
  }

  async function postBookmark(reaction) {
    try {
      const response = await fetch(authedUrl("/api/action"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reaction ? { action: "bookmark", reaction } : { action: "bookmark" }),
      });
      const result = await response.json().catch(() => ({}));
      showToast(result.message || (response.ok ? "Moment marked." : "Could not mark this moment."));
      if (response.ok) load();
    } catch (error) {
      showToast("Could not reach the local companion broker.");
    }
  }

  async function postCompanionAction(action, extra = {}) {
    try {
      const response = await fetch(authedUrl("/api/action"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, ...extra }),
      });
      const result = await response.json().catch(() => ({}));
      if (result.answer) {
        showAnswer(result.answer, result.answer_kind);
      } else {
        hideAnswer();
        showToast(result.message || (response.ok ? "Request sent." : "Could not send that request."));
      }
    } catch (error) {
      hideAnswer();
      showToast("Could not reach the local companion broker.");
    }
  }

  async function postQuestion(question) {
    const response = await fetch(authedUrl("/api/action"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "question", question }),
    });
    return response.json().catch(() => ({}));
  }

  document.querySelectorAll(".action-card").forEach((button) => {
    button.addEventListener("click", async () => {
      const action = button.dataset.action;
      button.disabled = true;
      try {
        if (action === "bookmark") {
          await postBookmark();
        } else {
          els.answerKind.textContent = "Checking within your playback boundary";
          els.answerText.textContent = "…";
          els.answerPanel.classList.remove("hidden");
          await postCompanionAction(action);
        }
      } finally {
        button.disabled = false;
      }
    });
  });

  els.askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = els.askInput.value.trim();
    if (!question) return;
    const submitButton = els.askForm.querySelector("button");
    submitButton.disabled = true;
    els.answerKind.textContent = "Checking within your playback boundary";
    els.answerText.textContent = "…";
    els.answerPanel.classList.remove("hidden");
    try {
      const result = await postQuestion(question);
      if (result.answer) {
        showAnswer(result.answer, result.answer_kind);
        els.askInput.value = "";
      } else {
        els.answerPanel.classList.add("hidden");
        showToast(result.message || "Could not answer that right now.");
      }
    } catch (error) {
      els.answerPanel.classList.add("hidden");
      showToast("Could not reach the local companion broker.");
    } finally {
      submitButton.disabled = false;
    }
  });

  document.querySelectorAll(".reaction-chip").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await postBookmark(button.dataset.reaction);
      } finally {
        button.disabled = false;
      }
    });
  });

  async function load() {
    try {
      const response = await fetch(authedUrl("/api/state"), { cache: "no-store", credentials: "same-origin" });
      if (response.status === 401 || response.status === 403) {
        setConnection("Locked", "offline");
        showLocked();
        return;
      }
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      latest = payload;
      latestPerf = performance.now();
      setConnection(payload && payload.playback ? "Live" : "Idle", payload && payload.playback ? "live" : "idle");
      render(payload);
    } catch (error) {
      setConnection("Offline", "offline");
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) load();
  });

  load();
  window.setInterval(load, 2500);
  window.setInterval(renderProgress, 1000);
})();
