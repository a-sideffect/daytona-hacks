(() => {
  const TYPE_META = {
    education: { label: "Education", emoji: "🎓", color: "#6366f1" },
    internship: { label: "Internship", emoji: "🚀", color: "#10b981" },
    entry_level: { label: "Entry-Level", emoji: "💼", color: "#f59e0b" },
    student_job: { label: "Student Job", emoji: "⚡", color: "#f43f5e" },
  };

  const SAMPLE_INVITE =
    "Hi! We loved your Figma project and would like to invite you to an interview with PixelKopi Studio for the Product Design Intern (UI/UX) role on 23 December 2026 at 2:30 PM SGT via Google Meet: https://meet.google.com/abc-defg-hij";

  const state = {
    lat: 1.2966,
    lng: 103.7764,
    activeTypes: new Set(["education", "internship", "entry_level", "student_job"]),
    matches: [],
    traces: [],
    savedIds: new Set(JSON.parse(localStorage.getItem("nextstep_saved") || "[]")),
    lastInterview: null,
    selectedOpp: null,
  };

  // ── Map Setup ──────────────────────────────────────────────────────────────
  const map = L.map("map", { zoomControl: true }).setView([state.lat, state.lng], 12);
  L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", {
    attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    maxZoom: 19,
  }).addTo(map);

  const markerLayer = L.layerGroup().addTo(map);
  const userPin = L.marker([state.lat, state.lng], {
    icon: L.divIcon({ className: "", html: '<div class="user-pin"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
    zIndexOffset: 1000,
  })
    .addTo(map)
    .bindTooltip("Your starting location", { direction: "top" });

  let radiusCircle = L.circle([state.lat, state.lng], {
    radius: 0,
    color: "#2563eb",
    weight: 1.5,
    fillColor: "#3b82f6",
    fillOpacity: 0.08,
  }).addTo(map);

  map.on("click", (e) => {
    setLocation(e.latlng.lat, e.latlng.lng, "custom");
    showToast("Moved starting pin — updating nearby matches...");
    runSearch();
  });

  // ── Helpers ────────────────────────────────────────────────────────────────
  const el = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const t = el("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.add("hidden"), 2800);
  }

  function setLocation(lat, lng, dropdownValue) {
    state.lat = lat;
    state.lng = lng;
    userPin.setLatLng([lat, lng]);
    radiusCircle.setLatLng([lat, lng]);
    if (dropdownValue) el("location-select").value = dropdownValue;
    updateRadiusCircle();
  }

  function updateRadiusCircle() {
    const val = Number(el("distance-range").value);
    if (val >= 26) {
      el("distance-label").textContent = "Any";
      radiusCircle.setRadius(0);
    } else {
      el("distance-label").textContent = `${val} km`;
      radiusCircle.setRadius(val * 1000);
    }
  }

  function persistSaved() {
    localStorage.setItem("nextstep_saved", JSON.stringify([...state.savedIds]));
    el("saved-count").textContent = String(state.savedIds.size);
  }

  // ── API Calls ──────────────────────────────────────────────────────────────
  function applySponsorHealthUI(sponsors) {
    if (!sponsors) return;
    el("cfg-qwen-model").value = sponsors.qwen?.model || "qwen-plus";
    el("cfg-nosana-model").value = sponsors.nosana?.model || "";
    el("cfg-alook-url").value = sponsors.alook?.endpoint || "http://localhost:15210";
    el("status-qwen-key").textContent = sponsors.qwen?.masked_key ? `(${sponsors.qwen.masked_key})` : "(not set)";
    el("status-daytona-key").textContent = sponsors.daytona?.masked_key ? `(${sponsors.daytona.masked_key})` : "(not set)";
    el("status-nosana-key").textContent = sponsors.nosana?.masked_key ? `(${sponsors.nosana.masked_key})` : "(not set)";
  }

  async function loadHealth() {
    try {
      const res = await fetch("/api/health");
      const data = await res.json();
      const anyLive = data.sponsors.qwen.ready || data.sponsors.daytona.ready || data.sponsors.nosana.ready;
      el("demo-mode-toggle").checked = data.demo_mode_default || !anyLive;
      applySponsorHealthUI(data.sponsors);
    } catch {
      // Keep default Demo Mode on
    }
  }

  async function runSearch() {
    const query = el("query-input").value.trim();
    const field = el("field-select").value;
    const paidRaw = el("paid-select").value;
    const workMode = el("mode-select").value;
    const distVal = Number(el("distance-range").value);
    const sortBy = el("sort-select").value;
    const demoMode = el("demo-mode-toggle").checked;

    const payload = {
      query,
      lat: state.lat,
      lng: state.lng,
      max_distance_km: distVal >= 26 ? null : distVal,
      types: [...state.activeTypes],
      fields: field ? [field] : [],
      paid: paidRaw === "" ? null : paidRaw === "true",
      work_modes: workMode ? [workMode] : [],
      sort_by: sortBy,
      demo_mode: demoMode,
    };

    el("search-btn").disabled = true;
    el("search-btn").textContent = "Searching...";

    try {
      const res = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      state.matches = data.matches || [];
      state.traces = data.traces || [];
      el("intent-banner").textContent = data.intent?.summary || "Showing nearby opportunities";
      renderSponsorBadges(data.traces || []);
      renderMapPins(state.matches);
      renderResultsList(state.matches);
    } catch (err) {
      showToast("Could not reach server. Please ensure FastAPI is running.");
      console.error(err);
    } finally {
      el("search-btn").disabled = false;
      el("search-btn").textContent = "Find Matches";
    }
  }

  function renderSponsorBadges(traces) {
    const mapBySponsor = {};
    for (const tr of traces) mapBySponsor[tr.sponsor] = tr;
    const q = mapBySponsor["Qwen Cloud"];
    const d = mapBySponsor["Daytona"];
    const n = mapBySponsor["Nosana"];

    const badge = (label, tr, fallbackClass = "mode-ready") => {
      if (!tr) return `<span class="sponsor-badge ${fallbackClass}">${escapeHtml(label)}</span>`;
      return `<span class="sponsor-badge mode-${escapeHtml(tr.mode)}">${escapeHtml(tr.sponsor)} · ${escapeHtml(tr.mode.toUpperCase())} (${tr.latency_ms}ms)</span>`;
    };

    el("sponsor-pills").innerHTML = [
      badge("Qwen Cloud", q),
      badge("Daytona", d),
      badge("Nosana", n),
      `<span class="sponsor-badge mode-ready">Alook · CLI Ready</span>`,
    ].join("");
  }

  function renderMapPins(matches) {
    markerLayer.clearLayers();
    for (const m of matches) {
      const meta = TYPE_META[m.type] || TYPE_META.internship;
      const icon = L.divIcon({
        className: "",
        html: `<div class="opp-pin" style="background:${meta.color}">${meta.emoji}</div>`,
        iconSize: [32, 32],
        iconAnchor: [16, 16],
      });
      const marker = L.marker([m.lat, m.lng], { icon })
        .bindTooltip(
          `<strong>${escapeHtml(m.title)}</strong><br/>${escapeHtml(m.organization)} · ${m.match_score}% match`,
          { direction: "top", offset: [0, -14] }
        )
        .on("click", () => openDetailDrawer(m));
      markerLayer.addLayer(marker);
    }
  }

  function renderResultsList(matches) {
    el("results-count").textContent = `${matches.length} ${matches.length === 1 ? "opportunity" : "opportunities"} found`;
    if (!matches.length) {
      el("results-list").innerHTML =
        `<div class="section-box"><strong>No exact matches right here.</strong><p class="muted">Try expanding your distance slider, switching on more opportunity types, or clicking Reset.</p></div>`;
      return;
    }

    el("results-list").innerHTML = matches
      .map((m) => {
        const meta = TYPE_META[m.type] || TYPE_META.internship;
        const urgent = m.days_left >= 0 && m.days_left <= 10;
        const saved = state.savedIds.has(m.id);
        return `
          <article class="card" data-id="${escapeHtml(m.id)}">
            <div class="card-top">
              <span class="badge-type badge-${escapeHtml(m.type)}">${meta.emoji} ${meta.label}</span>
              <span class="match-pill">${m.match_score}% match${saved ? " · ★" : ""}</span>
            </div>
            <h3>${escapeHtml(m.title)}</h3>
            <div class="card-org">${escapeHtml(m.organization)} · ${escapeHtml(m.neighborhood)}</div>
            <div class="card-meta">
              <span class="meta-tag">${m.work_mode === "remote" ? "Remote" : `${m.distance_km.toFixed(1)} km`}</span>
              <span class="meta-tag">${escapeHtml(m.compensation)}</span>
              <span class="meta-tag ${urgent ? "urgent" : ""}">${m.days_left >= 0 ? `${m.days_left}d left` : "Closed"}</span>
            </div>
            <p class="card-fit">✓ ${escapeHtml(m.why_it_fits[0] || m.summary)}</p>
          </article>
        `;
      })
      .join("");

    el("results-list").querySelectorAll(".card").forEach((card) => {
      card.addEventListener("click", () => {
        const found = state.matches.find((m) => m.id === card.dataset.id);
        if (found) {
          map.flyTo([found.lat, found.lng], 14, { duration: 0.6 });
          openDetailDrawer(found);
        }
      });
    });
  }

  // ── Drawers & Modals ───────────────────────────────────────────────────────
  function closeAllOverlays() {
    el("detail-overlay").classList.add("hidden");
    el("detail-drawer").classList.add("hidden");
    el("saved-drawer").classList.add("hidden");
    el("interview-modal").classList.add("hidden");
    el("trace-modal").classList.add("hidden");
    el("keys-modal").classList.add("hidden");
  }

  async function openKeysModal() {
    await loadHealth();
    el("detail-overlay").classList.remove("hidden");
    el("keys-modal").classList.remove("hidden");
  }

  async function saveSponsorKeys() {
    const payload = {
      qwen_api_key: el("cfg-qwen-key").value.trim() || null,
      qwen_model: el("cfg-qwen-model").value.trim() || null,
      daytona_api_key: el("cfg-daytona-key").value.trim() || null,
      nosana_api_key: el("cfg-nosana-key").value.trim() || null,
      nosana_model: el("cfg-nosana-model").value.trim() || null,
      alook_url: el("cfg-alook-url").value.trim() || null,
      persist_to_env: el("cfg-persist-env").checked,
    };
    const res = await fetch("/api/sponsors/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    // Clear password fields after save so secrets don't sit in DOM inputs
    el("cfg-qwen-key").value = "";
    el("cfg-daytona-key").value = "";
    el("cfg-nosana-key").value = "";
    applySponsorHealthUI(data.sponsors);
    if (data.any_live) {
      el("demo-mode-toggle").checked = false;
    }
    return data;
  }

  async function runSponsorVerification() {
    const box = el("verify-results");
    box.innerHTML = `<p class="muted">Running live probes across Qwen Cloud, Daytona, Nosana, and Alook...</p>`;
    try {
      const res = await fetch("/api/sponsors/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ alook_url: el("cfg-alook-url").value.trim() || null }),
      });
      const data = await res.json();
      applySponsorHealthUI(data.sponsors);
      box.innerHTML = `
        <div style="font-size:12.5px;font-weight:700;margin-top:4px;">Verified ${data.verified_count}/${data.total} sponsor products</div>
        ${data.results
          .map(
            (item) => `
            <div class="verify-card">
              <div class="card-top">
                <strong>${escapeHtml(item.name)}</strong>
                <span class="status-pill status-${escapeHtml(item.status)}">${escapeHtml(item.status)} · ${item.latency_ms}ms</span>
              </div>
              <div style="font-size:12px;">${escapeHtml(item.message)}</div>
              ${item.proof ? `<div class="verify-proof">✓ ${escapeHtml(item.proof)}</div>` : ""}
              ${item.fix_hint ? `<div class="verify-hint">💡 ${escapeHtml(item.fix_hint)}</div>` : ""}
            </div>
          `
          )
          .join("")}
      `;
      showToast(`Verified ${data.verified_count}/${data.total} sponsors`);
      // Refresh pills on the main screen
      runSearch();
    } catch {
      box.innerHTML = `<p class="muted">Could not reach verification endpoint.</p>`;
    }
  }

  function openDetailDrawer(m) {
    state.selectedOpp = m;
    const meta = TYPE_META[m.type] || TYPE_META.internship;
    const isSaved = state.savedIds.has(m.id);

    el("detail-content").innerHTML = `
      <div class="drawer-body">
        <span class="badge-type badge-${escapeHtml(m.type)}">${meta.emoji} ${meta.label} · ${escapeHtml(m.field)}</span>
        <h2 style="margin-top:8px;">${escapeHtml(m.title)}</h2>
        <div class="card-org">${escapeHtml(m.organization)} · ${escapeHtml(m.neighborhood)} · ${escapeHtml(m.work_mode.replace("_", " "))}</div>

        <div class="card-meta" style="margin-bottom:10px;">
          <span class="meta-tag">💰 ${escapeHtml(m.compensation)}</span>
          <span class="meta-tag">📍 ${m.distance_km.toFixed(1)} km away</span>
          <span class="meta-tag ${m.days_left <= 10 ? "urgent" : ""}">⏰ Due ${escapeHtml(m.deadline)} (${m.days_left}d left)</span>
        </div>

        <div class="section-box">
          <h4>Match Breakdown — ${m.match_score}% Fit</h4>
          <div class="score-bar-wrap"><div class="score-bar" style="width:${m.match_score}%"></div></div>
          <ul>${(m.why_it_fits || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
          ${
            m.missing_requirements?.length
              ? `<div style="margin-top:8px;"><strong style="font-size:12px;">What you may be missing:</strong><br/>${m.missing_requirements.map((g) => `<span class="gap-tag">${escapeHtml(g)}</span>`).join("")}</div>`
              : ""
          }
          <p style="font-size:12.5px;color:#0f766e;margin:10px 0 0;"><strong>Coach tip:</strong> ${escapeHtml(m.coach_tip)}</p>
        </div>

        <div class="row-gap" style="margin:12px 0;">
          <button id="toggle-save-btn" type="button" class="btn ${isSaved ? "btn-success" : "btn-ghost"}">
            ${isSaved ? "★ Saved" : "☆ Save Opportunity"}
          </button>
          <a href="${escapeHtml(m.apply_url)}" target="_blank" rel="noopener" class="btn btn-ghost" style="text-decoration:none;">Official Link ↗</a>
        </div>

        <div class="section-box">
          <h4>About &amp; Who It's For</h4>
          <p style="font-size:13px;margin:4px 0 8px;">${escapeHtml(m.summary)}</p>
          <p style="font-size:12.5px;color:#475569;margin:0;"><strong>For:</strong> ${escapeHtml(m.who_for)}</p>
        </div>

        <div class="section-box">
          <h4>Requirements &amp; How to Apply</h4>
          <ul>${(m.requirements || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("")}</ul>
          <p style="font-size:12.5px;margin:8px 0 0;"><strong>How to apply:</strong> ${escapeHtml(m.how_to_apply)}</p>
        </div>

        <div class="section-box" style="background:#f8fafc;">
          <h4>Tailored Application Helper (You Always Approve First)</h4>
          <input id="student-name-input" class="text-input" type="text" placeholder="Your name (optional)" />
          <textarea id="student-profile-input" rows="2" placeholder="Briefly share your background, e.g. Year 2 student, built a Figma campus app..."></textarea>
          <button id="draft-apply-btn" type="button" class="btn btn-primary">✨ Draft Tailored Application</button>
          <div id="draft-output" class="hidden" style="margin-top:10px;"></div>
        </div>
      </div>
    `;

    el("toggle-save-btn").addEventListener("click", () => {
      if (state.savedIds.has(m.id)) {
        state.savedIds.delete(m.id);
        showToast("Removed from saved list");
      } else {
        state.savedIds.add(m.id);
        showToast("Saved to your shortlist!");
      }
      persistSaved();
      renderResultsList(state.matches);
      openDetailDrawer(m);
    });

    el("draft-apply-btn").addEventListener("click", () => generateDraft(m));

    el("detail-overlay").classList.remove("hidden");
    el("detail-drawer").classList.remove("hidden");
  }

  async function generateDraft(m) {
    const out = el("draft-output");
    out.classList.remove("hidden");
    out.innerHTML = `<p class="muted">Drafting a tailored note with Qwen Cloud...</p>`;
    try {
      const res = await fetch("/api/apply-draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          opportunity_id: m.id,
          student_name: el("student-name-input").value.trim(),
          student_profile: el("student-profile-input").value.trim(),
          demo_mode: el("demo-mode-toggle").checked,
        }),
      });
      const data = await res.json();
      out.innerHTML = `
        <p style="font-size:12px;margin:4px 0;"><strong>Subject:</strong> ${escapeHtml(data.subject_line)}</p>
        <textarea id="draft-textarea" rows="6">${escapeHtml(data.draft_message)}</textarea>
        <strong style="font-size:12px;">Before you send:</strong>
        <ul style="font-size:12px;margin:4px 0 8px;">${(data.checklist || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>
        <div class="approval-box">
          <label>
            <input id="approve-checkbox" type="checkbox" />
            <span>I have reviewed and approve this application draft before sending.</span>
          </label>
          <div class="row-gap" style="margin-top:8px;">
            <button id="copy-approved-btn" type="button" class="btn btn-success" disabled>Approve &amp; Copy Draft</button>
          </div>
        </div>
      `;
      const cb = el("approve-checkbox");
      const btn = el("copy-approved-btn");
      cb.addEventListener("change", () => (btn.disabled = !cb.checked));
      btn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(el("draft-textarea").value);
          showToast("Approved & copied to clipboard! Paste into the official portal.");
        } catch {
          showToast("Approved! Select and copy the draft text above.");
        }
      });
    } catch {
      out.innerHTML = `<p class="muted">Could not generate draft right now. Please try again.</p>`;
    }
  }

  function openSavedDrawer() {
    const saved = state.matches.filter((m) => state.savedIds.has(m.id));
    if (!saved.length && state.savedIds.size === 0) {
      el("saved-list").innerHTML = `<p class="muted">No saved opportunities yet. Click ★ Save on any pin to shortlist it here.</p>`;
    } else if (!saved.length) {
      el("saved-list").innerHTML = `<p class="muted">You have ${state.savedIds.size} saved item(s) hidden by current filters. Click Reset to view all.</p>`;
    } else {
      el("saved-list").innerHTML = saved
        .map(
          (m) => `
          <div class="card" data-saved-id="${escapeHtml(m.id)}">
            <strong>${escapeHtml(m.title)}</strong>
            <div class="card-org">${escapeHtml(m.organization)} · Due ${escapeHtml(m.deadline)}</div>
          </div>
        `
        )
        .join("");
      el("saved-list").querySelectorAll("[data-saved-id]").forEach((node) => {
        node.addEventListener("click", () => {
          const opp = state.matches.find((x) => x.id === node.dataset.savedId);
          if (opp) {
            closeAllOverlays();
            openDetailDrawer(opp);
          }
        });
      });
    }
    el("detail-overlay").classList.remove("hidden");
    el("saved-drawer").classList.remove("hidden");
  }

  async function parseInterview() {
    const text = el("interview-text").value.trim();
    if (!text) {
      showToast("Paste an interview invitation or click Load Sample Invite.");
      return;
    }
    const box = el("interview-result");
    box.classList.remove("hidden");
    box.innerHTML = `<p class="muted">Recognizing interview details...</p>`;
    try {
      const res = await fetch("/api/parse-interview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, demo_mode: el("demo-mode-toggle").checked }),
      });
      const data = await res.json();
      state.lastInterview = data.event;
      const ev = data.event;
      box.innerHTML = `
        <h3 style="margin:0 0 4px;">${escapeHtml(ev.title)}</h3>
        <div style="font-size:13px;margin-bottom:8px;">
          <div>📅 <strong>${escapeHtml(ev.date)}</strong> · ${escapeHtml(ev.start_time)}–${escapeHtml(ev.end_time)} (${escapeHtml(ev.timezone)})</div>
          <div>📍 ${escapeHtml(ev.location_or_link)}</div>
        </div>
        <div class="row-gap" style="margin-bottom:8px;">
          <a href="${escapeHtml(data.google_calendar_url)}" target="_blank" rel="noopener" class="btn btn-primary" style="text-decoration:none;">Add to Google Calendar ↗</a>
          <button id="download-ics-btn" type="button" class="btn btn-ghost">Download .ics</button>
          <button id="notify-btn" type="button" class="btn btn-accent">🔔 Set Reminder</button>
        </div>
        <strong style="font-size:12px;">Quick prep tips:</strong>
        <ul style="font-size:12px;margin:4px 0 0;">${(ev.prep_tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
      `;

      el("download-ics-btn").addEventListener("click", () => {
        const blob = new Blob([data.ics_content], { type: "text/calendar;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "nextstep-interview.ics";
        a.click();
        URL.revokeObjectURL(url);
        showToast("Downloaded .ics calendar file with 30-min reminder!");
      });

      el("notify-btn").addEventListener("click", async () => {
        if ("Notification" in window && Notification.permission === "default") {
          await Notification.requestPermission();
        }
        if ("Notification" in window && Notification.permission === "granted") {
          new Notification("NextStep Map Interview Reminder", { body: data.notification_preview });
        }
        showToast(data.notification_preview);
      });
    } catch {
      box.innerHTML = `<p class="muted">Could not parse interview invite right now.</p>`;
    }
  }

  function openTraceModal() {
    if (!state.traces.length) {
      el("trace-content").innerHTML = `<p class="muted">Run a search to inspect sponsor traces.</p>`;
    } else {
      el("trace-content").innerHTML = state.traces
        .map(
          (tr) => `
          <div class="trace-card">
            <div class="card-top">
              <strong>${escapeHtml(tr.sponsor)} — ${escapeHtml(tr.action)}</strong>
              <span class="sponsor-badge mode-${escapeHtml(tr.mode)}">${escapeHtml(tr.mode.toUpperCase())} · ${tr.latency_ms}ms</span>
            </div>
            <p style="font-size:12.5px;margin:4px 0;">${escapeHtml(tr.summary)}</p>
            ${tr.evidence ? `<pre>${escapeHtml(JSON.stringify(tr.evidence, null, 2))}</pre>` : ""}
          </div>
        `
        )
        .join("");
    }
    el("detail-overlay").classList.remove("hidden");
    el("trace-modal").classList.remove("hidden");
  }

  // ── Event Wiring ───────────────────────────────────────────────────────────
  el("search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runSearch();
  });

  document.querySelectorAll(".chip-preset").forEach((btn) => {
    btn.addEventListener("click", () => {
      el("query-input").value = btn.dataset.query;
      runSearch();
    });
  });

  document.querySelectorAll(".type-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const t = btn.dataset.type;
      if (state.activeTypes.has(t)) {
        if (state.activeTypes.size > 1) {
          state.activeTypes.delete(t);
          btn.classList.remove("active");
        }
      } else {
        state.activeTypes.add(t);
        btn.classList.add("active");
      }
      runSearch();
    });
  });

  ["field-select", "paid-select", "mode-select", "sort-select", "demo-mode-toggle"].forEach((id) => {
    el(id).addEventListener("change", runSearch);
  });

  el("distance-range").addEventListener("input", updateRadiusCircle);
  el("distance-range").addEventListener("change", runSearch);

  el("location-select").addEventListener("change", (e) => {
    if (e.target.value === "custom") return;
    const [lat, lng] = e.target.value.split(",").map(Number);
    setLocation(lat, lng);
    map.flyTo([lat, lng], 13, { duration: 0.6 });
    runSearch();
  });

  el("reset-filters-btn").addEventListener("click", () => {
    el("query-input").value = "";
    el("field-select").value = "";
    el("paid-select").value = "";
    el("mode-select").value = "";
    el("sort-select").value = "match";
    el("distance-range").value = "26";
    state.activeTypes = new Set(["education", "internship", "entry_level", "student_job"]);
    document.querySelectorAll(".type-pill").forEach((b) => b.classList.add("active"));
    setLocation(1.2966, 103.7764, "1.2966,103.7764");
    map.flyTo([1.2966, 103.7764], 12);
    runSearch();
  });

  el("saved-btn").addEventListener("click", openSavedDrawer);
  el("keys-btn").addEventListener("click", openKeysModal);
  el("keys-bar-btn").addEventListener("click", openKeysModal);
  el("save-keys-btn").addEventListener("click", async () => {
    await saveSponsorKeys();
    showToast("Sponsor settings saved locally!");
  });
  el("save-verify-btn").addEventListener("click", async () => {
    await saveSponsorKeys();
    await runSponsorVerification();
  });
  el("verify-only-btn").addEventListener("click", runSponsorVerification);
  el("interview-btn").addEventListener("click", () => {
    el("detail-overlay").classList.remove("hidden");
    el("interview-modal").classList.remove("hidden");
  });
  el("trace-btn").addEventListener("click", openTraceModal);
  el("load-sample-interview-btn").addEventListener("click", () => {
    el("interview-text").value = SAMPLE_INVITE;
  });
  el("parse-interview-btn").addEventListener("click", parseInterview);

  ["detail-overlay", "close-detail-btn", "close-saved-btn", "close-interview-btn", "close-trace-btn", "close-keys-btn"].forEach((id) => {
    el(id).addEventListener("click", closeAllOverlays);
  });

  // Boot
  persistSaved();
  updateRadiusCircle();
  loadHealth().then(runSearch);
})();
