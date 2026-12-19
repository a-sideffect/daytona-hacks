(() => {
  const TYPE_LABELS = {
    education: "Education",
    internship: "Internship",
    entry_level: "Entry-level",
    student_job: "Student job",
  };
  const MODE_LABELS = { in_person: "In person", hybrid: "Hybrid", remote: "Remote" };
  const ALL_TYPES = Object.keys(TYPE_LABELS);
  const HOME = [1.2966, 103.7764];
  const MAX_DISTANCE = 26; // slider's last stop means "any distance"
  const GROUP_PX = 34; // pins closer than this on screen are grouped

  const SAMPLE_INVITE =
    "Hi! We loved your Figma project and would like to invite you to an interview with PixelKopi Studio for the Product Design Intern (UI/UX) role on 23 December 2026 at 2:30 PM SGT via Google Meet: https://meet.google.com/abc-defg-hij";

  const state = {
    lat: HOME[0],
    lng: HOME[1],
    activeTypes: new Set(ALL_TYPES),
    matches: [],
    traces: [],
    searched: false, // true once results answer a typed query, so match scores mean something
    savedIds: new Set(JSON.parse(localStorage.getItem("nextstep_saved") || "[]")),
    selected: null,
    returnView: "list",
  };

  // ── Helpers ────────────────────────────────────────────────────────────────
  const el = (id) => document.getElementById(id);
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}" /></svg>`;
  const listHtml = (items) => `<ul>${(items || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>`;
  const distanceText = (m) => (m.work_mode === "remote" ? "Remote" : `${m.distance_km.toFixed(1)} km`);
  const isUrgent = (m) => m.days_left >= 0 && m.days_left <= 10;

  function daysText(m) {
    if (m.days_left < 0) return "Closed";
    if (m.days_left === 0) return "Closes today";
    return `${m.days_left} ${m.days_left === 1 ? "day" : "days"} left`;
  }

  function dateText(iso) {
    const d = new Date(`${iso}T00:00:00`);
    return isNaN(d) ? iso : d.toLocaleDateString("en-SG", { day: "numeric", month: "short", year: "numeric" });
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((res) => {
      if (!res.ok) throw new Error(`${url} returned ${res.status}`);
      return res.json();
    });
  }

  function showToast(msg) {
    const t = el("toast");
    t.textContent = msg;
    // A popover sits in the top layer, so the message stays visible over an open dialog
    if (t.matches(":popover-open")) t.hidePopover();
    t.showPopover();
    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => t.hidePopover(), 2800);
  }

  // ── Map ────────────────────────────────────────────────────────────────────
  const map = L.map("map", {
    zoomControl: false,
    minZoom: 10,
    maxZoom: 18,
    maxBounds: [[1.1, 103.5], [1.55, 104.15]],
    zoomSnap: 0.5,
  }).setView(HOME, 12);
  L.control.zoom({ position: "topright" }).addTo(map);
  map.attributionControl.setPrefix(false);

  function addBasemap() {
    const credit = '<a href="https://openfreemap.org">OpenFreeMap</a> &copy; <a href="https://www.openmaptiles.org/">OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
    const canvas = document.createElement("canvas");
    if (L.maplibreGL && canvas.getContext("webgl2")) {
      L.maplibreGL({ style: window.NEXTSTEP_MAP_STYLE, attributionControl: false }).addTo(map);
      map.attributionControl.addAttribution(credit);
      return;
    }
    // Browsers without WebGL get Singapore's official plain-image map instead
    L.tileLayer("https://www.onemap.gov.sg/maps/tiles/Grey/{z}/{x}/{y}.png", {
      minZoom: 11,
      maxZoom: 18,
      attribution: '<a href="https://www.onemap.gov.sg/">OneMap</a> &copy; contributors | <a href="https://www.sla.gov.sg/">Singapore Land Authority</a>',
    }).addTo(map);
  }
  addBasemap();

  const pinLayer = L.layerGroup().addTo(map);
  const radiusCircle = L.circle(HOME, {
    radius: 0,
    stroke: false,
    color: "#0b6448",
    weight: 1.5,
    fillColor: "#0b6448",
    fillOpacity: 0.06,
    interactive: false,
  }).addTo(map);
  const route = L.polyline([], { color: "#17211d", weight: 3, dashArray: "1 8", interactive: false }).addTo(map);
  let routeLabel = null;

  const userPin = L.marker(HOME, {
    icon: L.divIcon({ className: "", html: '<div class="you"></div>', iconSize: [18, 18] }),
    zIndexOffset: 1000,
    draggable: true,
    keyboard: false,
  })
    .addTo(map)
    .bindTooltip("Your starting point", { direction: "top", offset: [0, -8] });

  function moveStart(latlng) {
    setLocation(latlng.lat, latlng.lng, "custom");
    el("map-hint").hidden = true;
    runSearch();
  }
  map.on("click", (e) => moveStart(e.latlng));
  userPin.on("dragend", () => moveStart(userPin.getLatLng()));
  map.on("zoomend", renderPins);

  function flyTo(latlng, zoom) {
    if (reducedMotion) map.setView(latlng, zoom);
    else map.flyTo(latlng, zoom, { duration: 0.6 });
  }

  function setLocation(lat, lng, dropdownValue) {
    state.lat = lat;
    state.lng = lng;
    userPin.setLatLng([lat, lng]);
    radiusCircle.setLatLng([lat, lng]);
    if (dropdownValue) el("location-select").value = dropdownValue;
  }

  function updateRadius() {
    const km = Number(el("distance-range").value);
    const any = km >= MAX_DISTANCE;
    el("distance-label").textContent = any ? "Any" : `${km} km`;
    radiusCircle.setRadius(any ? 0 : km * 1000);
    radiusCircle.setStyle({ stroke: !any, fill: !any });
  }

  const isNarrow = () => map.getSize().x < 500;

  let firstFit = true;

  function fitToResults() {
    if (!state.matches.length) return;
    const bounds = L.latLngBounds(state.matches.map((m) => [m.lat, m.lng])).extend([state.lat, state.lng]);
    map.fitBounds(bounds, { padding: isNarrow() ? [28, 28] : [44, 44], maxZoom: 15, animate: !firstFit && !reducedMotion });
    firstFit = false;
  }

  // Groups pins that would overlap at the current zoom. The open opportunity always keeps its own pin.
  function groupMatches() {
    const groups = [];
    for (const m of state.matches) {
      const point = map.latLngToLayerPoint([m.lat, m.lng]);
      const alone = state.selected?.id === m.id;
      const near = !alone && groups.find((g) => !g.alone && g.point.distanceTo(point) < GROUP_PX);
      if (near) near.items.push(m);
      else groups.push({ point, alone, items: [m] });
    }
    return groups;
  }

  let pinsById = new Map();

  function renderPins() {
    pinLayer.clearLayers();
    pinsById = new Map();
    for (const { items } of groupMatches()) {
      const single = items.length === 1 ? items[0] : null;
      const bounds = L.latLngBounds(items.map((m) => [m.lat, m.lng]));
      const active = single && state.selected?.id === single.id;
      const marker = L.marker(bounds.getCenter(), {
        icon: L.divIcon({
          className: "",
          html: single
            ? `<div class="pin${active ? " is-active" : ""}" data-type="${escapeHtml(single.type)}">${icon(single.type)}</div>`
            : `<div class="pin pin-group">${items.length}</div>`,
          iconSize: [32, 32],
        }),
        zIndexOffset: active ? 900 : 0,
      });
      if (single) {
        marker
          .bindTooltip(
            `<strong>${escapeHtml(single.title)}</strong><br><span>${escapeHtml(single.organization)}, ${escapeHtml(single.neighborhood)}</span>`,
            { direction: "top", offset: [0, -16] }
          )
          .on("click", () => openDetail(single));
      } else {
        marker.on("click", () => map.fitBounds(bounds, { padding: [90, 90], maxZoom: 18, animate: !reducedMotion }));
      }
      pinLayer.addLayer(marker);
      marker
        .getElement()
        .setAttribute("aria-label", single ? `${single.title}, ${single.organization}` : `${items.length} opportunities, zoom in`);
      for (const m of items) pinsById.set(m.id, marker);
    }
  }

  function highlightPin(id, on) {
    if (state.selected?.id === id) return;
    pinsById.get(id)?.getElement()?.querySelector(".pin")?.classList.toggle("is-active", on);
  }

  // Draws the straight-line distance from the starting point to one opportunity
  function drawRoute(m) {
    routeLabel?.remove();
    routeLabel = null;
    if (!m || m.work_mode === "remote") {
      route.setLatLngs([]);
      return;
    }
    const from = [state.lat, state.lng];
    route.setLatLngs([from, [m.lat, m.lng]]);
    if (m.distance_km < 0.5) return; // too short for the label to fit beside the pins
    routeLabel = L.tooltip({ permanent: true, direction: "center", className: "route-label" })
      .setLatLng([(from[0] + m.lat) / 2, (from[1] + m.lng) / 2])
      .setContent(distanceText(m))
      .addTo(map);
  }

  // ── Panel views ────────────────────────────────────────────────────────────
  function showView(name) {
    for (const v of ["list", "saved", "detail"]) el(`view-${v}`).hidden = v !== name;
    el("panel").scrollTop = 0;
  }

  function leaveDetail() {
    state.selected = null;
    drawRoute(null);
    renderPins();
  }

  function goBack() {
    const wasDetail = !el("view-detail").hidden;
    const id = state.selected?.id;
    if (wasDetail) leaveDetail();
    if (wasDetail && state.returnView === "saved") return openSaved();
    showView("list");
    const row = id && el("results-list").querySelector(`[data-id="${CSS.escape(id)}"]`);
    if (row) {
      row.scrollIntoView({ block: "center" });
      row.focus({ preventScroll: true });
    }
  }

  // ── Search ─────────────────────────────────────────────────────────────────
  function updateFilterState() {
    const set = [
      el("field-select").value,
      el("paid-select").value,
      el("mode-select").value,
      Number(el("distance-range").value) < MAX_DISTANCE,
    ].filter(Boolean).length;
    el("filter-count").textContent = String(set);
    el("filter-count").hidden = !set;
    const moved = state.lat !== HOME[0] || state.lng !== HOME[1];
    el("reset-filters-btn").hidden = !(
      set || moved || el("query-input").value.trim() || state.activeTypes.size < ALL_TYPES.length
    );
  }

  let searchSeq = 0;

  async function runSearch({ fit = false } = {}) {
    const seq = ++searchSeq;
    const query = el("query-input").value.trim();
    const field = el("field-select").value;
    const paid = el("paid-select").value;
    const workMode = el("mode-select").value;
    const km = Number(el("distance-range").value);

    updateFilterState();
    el("results-list").setAttribute("aria-busy", "true");
    try {
      const data = await postJson("/api/search", {
        query,
        lat: state.lat,
        lng: state.lng,
        max_distance_km: km >= MAX_DISTANCE ? null : km,
        types: [...state.activeTypes],
        fields: field ? [field] : [],
        paid: paid === "" ? null : paid === "true",
        work_modes: workMode ? [workMode] : [],
        sort_by: document.querySelector('[name="sort"]:checked').value,
        demo_mode: el("demo-mode-toggle").checked,
      });
      if (seq !== searchSeq) return; // a newer search has started
      state.matches = data.matches || [];
      state.traces = data.traces || [];
      state.searched = Boolean(query);
      el("intent-banner").textContent = data.intent?.summary || "";
      el("intent-banner").hidden = !query || !data.intent?.summary;

      if (state.selected) {
        const fresh = state.matches.find((m) => m.id === state.selected.id);
        if (fresh && !fit) openDetail(fresh, { move: false });
        else {
          leaveDetail();
          showView("list");
        }
      } else if (fit) showView("list");

      renderResults();
      if (fit) fitToResults();
      renderPins();
    } catch (err) {
      if (seq !== searchSeq) return;
      console.error(err);
      el("results-count").textContent = "Search unavailable";
      el("results-list").innerHTML =
        `<div class="empty"><p>The server did not respond. Check that it is running, then try again.</p><button type="button" class="btn" data-retry>Try again</button></div>`;
      el("results-list").querySelector("[data-retry]").addEventListener("click", () => runSearch());
    } finally {
      if (seq === searchSeq) el("results-list").removeAttribute("aria-busy");
    }
  }

  function rowHtml(m, showMatch) {
    return `
      <button type="button" class="result-row" data-type="${escapeHtml(m.type)}" data-id="${escapeHtml(m.id)}">
        <span class="badge">${icon(m.type)}</span>
        <span>
          <span class="result-title">${escapeHtml(m.title)}</span>
          <span class="result-org">${escapeHtml(m.organization)}, ${escapeHtml(m.neighborhood)}</span>
          <span class="result-facts">${escapeHtml(m.compensation)}</span>
          <span class="result-org">${distanceText(m)} · <span class="${isUrgent(m) ? "urgent" : ""}">${daysText(m)}</span></span>
        </span>
        ${showMatch ? `<span class="result-match">${m.match_score}% match</span>` : "<span></span>"}
      </button>`;
  }

  function wireRows(container, items, returnView) {
    container.querySelectorAll(".result-row").forEach((row) => {
      const m = items.find((x) => x.id === row.dataset.id);
      row.addEventListener("click", () => openDetail(m, { returnView }));
      row.addEventListener("mouseenter", () => highlightPin(m.id, true));
      row.addEventListener("mouseleave", () => highlightPin(m.id, false));
    });
  }

  function renderResults() {
    const { matches } = state;
    el("results-count").textContent = `${matches.length} ${matches.length === 1 ? "opportunity" : "opportunities"}`;
    if (!matches.length) {
      el("results-list").innerHTML =
        `<div class="empty"><p>Nothing matches these filters. Try a longer distance or more opportunity types.</p><button type="button" class="btn" data-reset>Reset filters</button></div>`;
      el("results-list").querySelector("[data-reset]").addEventListener("click", resetFilters);
      return;
    }
    el("results-list").innerHTML = matches.map((m) => rowHtml(m, state.searched)).join("");
    wireRows(el("results-list"), matches, "list");
  }

  function resetFilters() {
    el("query-input").value = "";
    el("field-select").value = "";
    el("paid-select").value = "";
    el("mode-select").value = "";
    document.querySelector('[name="sort"][value="match"]').checked = true;
    el("distance-range").value = String(MAX_DISTANCE);
    state.activeTypes = new Set(ALL_TYPES);
    document.querySelectorAll(".type").forEach((b) => b.setAttribute("aria-pressed", "true"));
    setLocation(HOME[0], HOME[1], HOME.join(","));
    updateRadius();
    runSearch({ fit: true });
  }

  // ── Opportunity detail ─────────────────────────────────────────────────────
  function openDetail(m, { move = true, returnView } = {}) {
    if (returnView) state.returnView = returnView;
    else if (!state.selected) state.returnView = "list";
    state.selected = m;

    el("view-detail").innerHTML = `
      <button type="button" class="btn btn-text back" data-back>${icon("back")}${state.returnView === "saved" ? "Saved" : "All opportunities"}</button>
      <article class="detail">
        <h2 tabindex="-1">${escapeHtml(m.title)}</h2>
        <p class="org">${escapeHtml(m.organization)}, ${escapeHtml(m.neighborhood)}</p>

        <dl class="facts">
          <dt>Type</dt><dd data-type="${escapeHtml(m.type)}"><span class="badge-text">${TYPE_LABELS[m.type] || ""}</span>, ${escapeHtml(m.field)}</dd>
          <dt>Pay</dt><dd>${escapeHtml(m.compensation)}</dd>
          <dt>Work mode</dt><dd>${MODE_LABELS[m.work_mode] || escapeHtml(m.work_mode)}</dd>
          <dt>Distance</dt><dd>${m.distance_km.toFixed(1)} km from your starting point</dd>
          <dt>Deadline</dt><dd>${escapeHtml(dateText(m.deadline))} <span class="${isUrgent(m) ? "urgent" : "muted"}">(${daysText(m).toLowerCase()})</span></dd>
        </dl>

        <div class="row">
          <button id="toggle-save-btn" type="button" class="btn"></button>
          <a href="${escapeHtml(m.apply_url)}" target="_blank" rel="noopener" class="btn">Official page</a>
        </div>

        <section>
          <h3>Why it fits: ${m.match_score}% match</h3>
          ${listHtml(m.why_it_fits)}
          ${m.missing_requirements?.length ? `<h3>What you may be missing</h3>${listHtml(m.missing_requirements)}` : ""}
          ${m.coach_tip ? `<h3>Coach tip</h3><p>${escapeHtml(m.coach_tip)}</p>` : ""}
        </section>

        <section>
          <h3>About</h3>
          <p>${escapeHtml(m.summary)}</p>
          <h3>Who it's for</h3>
          <p>${escapeHtml(m.who_for)}</p>
          <h3>Requirements</h3>
          ${listHtml(m.requirements)}
          <h3>How to apply</h3>
          <p>${escapeHtml(m.how_to_apply)}</p>
        </section>

        <section>
          <h3>Draft your application</h3>
          <p class="muted">You review and approve it before anything is copied.</p>
          <div class="draft-form">
            <input id="student-name-input" type="text" aria-label="Your name (optional)" placeholder="Your name (optional)" autocomplete="name" />
            <textarea id="student-profile-input" rows="3" aria-label="Your background" placeholder="Your background, e.g. Year 2 student, built a Figma campus app"></textarea>
            <button id="draft-apply-btn" type="button" class="btn btn-primary">Draft Tailored Application</button>
          </div>
          <div id="draft-output" aria-live="polite"></div>
        </section>
      </article>`;

    const saveBtn = el("toggle-save-btn");
    const paintSave = () => {
      const saved = state.savedIds.has(m.id);
      saveBtn.setAttribute("aria-pressed", String(saved));
      saveBtn.innerHTML = `${icon("bookmark")}${saved ? "Saved" : "Save"}`;
    };
    paintSave();
    saveBtn.addEventListener("click", () => {
      if (!state.savedIds.delete(m.id)) state.savedIds.add(m.id);
      persistSaved();
      paintSave();
    });
    el("view-detail").querySelector("[data-back]").addEventListener("click", goBack);
    el("draft-apply-btn").addEventListener("click", () => generateDraft(m));

    el("map-hint").hidden = true;
    showView("detail");
    drawRoute(m);
    renderPins();
    if (move) {
      el("view-detail").querySelector("h2").focus({ preventScroll: true });
      if (m.work_mode === "remote") flyTo([m.lat, m.lng], 14);
      else
        map.fitBounds([[state.lat, state.lng], [m.lat, m.lng]], { padding: isNarrow() ? [44, 44] : [80, 80], maxZoom: 15, animate: !reducedMotion });
    }
  }

  async function generateDraft(m) {
    const out = el("draft-output");
    const btn = el("draft-apply-btn");
    btn.disabled = true;
    out.innerHTML = `<p class="draft muted">Writing your draft...</p>`;
    try {
      const data = await postJson("/api/apply-draft", {
        opportunity_id: m.id,
        student_name: el("student-name-input").value.trim(),
        student_profile: el("student-profile-input").value.trim(),
        demo_mode: el("demo-mode-toggle").checked,
      });
      if (!out.isConnected) return; // the student has moved on to another opportunity
      out.innerHTML = `
        <div class="draft">
          <p><strong>Subject:</strong> ${escapeHtml(data.subject_line)}</p>
          <textarea id="draft-textarea" rows="9" aria-label="Application draft">${escapeHtml(data.draft_message)}</textarea>
          <div><h3>Before you send</h3>${listHtml(data.checklist)}</div>
          <label class="check">
            <input id="approve-checkbox" type="checkbox" />
            <span>I have reviewed and approve this draft</span>
          </label>
          <button id="copy-approved-btn" type="button" class="btn btn-primary" disabled>Approve &amp; Copy Draft</button>
        </div>`;
      const copyBtn = el("copy-approved-btn");
      el("approve-checkbox").addEventListener("change", (e) => (copyBtn.disabled = !e.target.checked));
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(el("draft-textarea").value);
          showToast("Copied. Paste it into the official page");
        } catch {
          el("draft-textarea").select();
          showToast("Could not copy automatically. The text is selected for you");
        }
      });
    } catch {
      if (out.isConnected) out.innerHTML = `<p class="draft">The draft could not be written. Please try again.</p>`;
    } finally {
      btn.disabled = false;
    }
  }

  // ── Saved ──────────────────────────────────────────────────────────────────
  function persistSaved() {
    localStorage.setItem("nextstep_saved", JSON.stringify([...state.savedIds]));
    el("saved-count").textContent = String(state.savedIds.size);
  }

  async function openSaved() {
    if (state.selected) leaveDetail();
    showView("saved");
    const box = el("saved-list");
    if (!state.savedIds.size) {
      box.innerHTML = `<div class="empty"><p>Nothing saved yet. Open an opportunity and choose Save to keep it here.</p></div>`;
      return;
    }
    // Filters can hide saved items from the current results, so look the rest up
    let items = state.matches.filter((m) => state.savedIds.has(m.id));
    if (items.length < state.savedIds.size) {
      try {
        const res = await fetch(`/api/opportunities?lat=${state.lat}&lng=${state.lng}`);
        const { matches } = await res.json();
        const found = new Set(items.map((m) => m.id));
        items = items.concat(matches.filter((m) => state.savedIds.has(m.id) && !found.has(m.id)));
      } catch (err) {
        console.error(err);
        showToast("Some saved items could not be loaded");
      }
    }
    items.sort((a, b) => a.days_left - b.days_left);
    box.innerHTML = items.map((m) => rowHtml(m, false)).join("");
    wireRows(box, items, "saved");
  }

  // ── Interview ──────────────────────────────────────────────────────────────
  async function parseInterview() {
    const text = el("interview-text").value.trim();
    if (!text) {
      el("interview-text").focus();
      showToast("Paste an invitation first");
      return;
    }
    const box = el("interview-result");
    box.hidden = false;
    box.innerHTML = `<p class="muted">Reading the invitation...</p>`;
    try {
      const data = await postJson("/api/parse-interview", { text, demo_mode: el("demo-mode-toggle").checked });
      const ev = data.event;
      box.innerHTML = `
        <h3>${escapeHtml(ev.title)}</h3>
        <dl class="facts">
          <dt>Date</dt><dd>${escapeHtml(dateText(ev.date))}</dd>
          <dt>Time</dt><dd>${escapeHtml(ev.start_time)} - ${escapeHtml(ev.end_time)} (${escapeHtml(ev.timezone)})</dd>
          <dt>Where</dt><dd>${escapeHtml(ev.location_or_link)}</dd>
        </dl>
        <div class="row">
          <a href="${escapeHtml(data.google_calendar_url)}" target="_blank" rel="noopener" class="btn btn-primary">Add to Google Calendar</a>
          <button id="download-ics-btn" type="button" class="btn">Download .ics</button>
          <button id="notify-btn" type="button" class="btn">Set Reminder</button>
        </div>
        ${ev.prep_tips?.length ? `<h3>Prepare</h3>${listHtml(ev.prep_tips)}` : ""}`;

      el("download-ics-btn").addEventListener("click", () => {
        const url = URL.createObjectURL(new Blob([data.ics_content], { type: "text/calendar;charset=utf-8" }));
        const a = document.createElement("a");
        a.href = url;
        a.download = "nextstep-interview.ics";
        a.click();
        URL.revokeObjectURL(url);
        showToast("Calendar file downloaded with a 30-minute reminder");
      });

      el("notify-btn").addEventListener("click", async () => {
        if ("Notification" in window && Notification.permission === "default") await Notification.requestPermission();
        if ("Notification" in window && Notification.permission === "granted") {
          new Notification("NextStep Map Interview Reminder", { body: data.notification_preview });
        }
        showToast(data.notification_preview);
      });
    } catch {
      box.innerHTML = `<p>The invitation could not be read. Check that it includes a date and time, then try again.</p>`;
    }
  }

  // ── Sponsor tools ──────────────────────────────────────────────────────────
  function openTrace() {
    el("trace-content").innerHTML = state.traces.length
      ? state.traces
          .map(
            (tr) => `
          <div class="step">
            <div class="step-head"><strong>${escapeHtml(tr.sponsor)}: ${escapeHtml(tr.action)}</strong><span class="mode-${escapeHtml(tr.mode)}">${escapeHtml(tr.mode)}, ${tr.latency_ms} ms</span></div>
            <p>${escapeHtml(tr.summary)}</p>
            ${tr.evidence ? `<pre>${escapeHtml(JSON.stringify(tr.evidence, null, 2))}</pre>` : ""}
          </div>`
          )
          .join("")
      : `<p>Run a search first to see its steps.</p>`;
    el("trace-modal").showModal();
  }

  function applySponsorHealth(sponsors) {
    if (!sponsors) return;
    el("cfg-qwen-model").value = sponsors.qwen?.model || "qwen-plus";
    el("cfg-nosana-model").value = sponsors.nosana?.model || "";
    el("cfg-alook-url").value = sponsors.alook?.endpoint || "http://localhost:15210";
    for (const name of ["qwen", "daytona", "nosana"]) {
      const key = sponsors[name]?.masked_key;
      el(`status-${name}-key`).textContent = key ? `(${key})` : "(not set)";
    }
  }

  async function loadHealth({ setDemo = false } = {}) {
    try {
      const data = await fetch("/api/health").then((r) => r.json());
      const s = data.sponsors;
      const anyLive = s.qwen.ready || s.daytona.ready || s.nosana.ready;
      if (setDemo) el("demo-mode-toggle").checked = data.demo_mode_default || !anyLive;
      applySponsorHealth(s);
    } catch {
      // Keep Demo Mode on
    }
  }

  async function saveSponsorKeys() {
    const value = (id) => el(id).value.trim() || null;
    const data = await postJson("/api/sponsors/config", {
      qwen_api_key: value("cfg-qwen-key"),
      qwen_model: value("cfg-qwen-model"),
      daytona_api_key: value("cfg-daytona-key"),
      nosana_api_key: value("cfg-nosana-key"),
      nosana_model: value("cfg-nosana-model"),
      alook_url: value("cfg-alook-url"),
      persist_to_env: el("cfg-persist-env").checked,
    });
    // Clear key fields after saving so secrets don't sit in the page
    for (const name of ["qwen", "daytona", "nosana"]) el(`cfg-${name}-key`).value = "";
    applySponsorHealth(data.sponsors);
    if (data.any_live) el("demo-mode-toggle").checked = false;
  }

  async function verifySponsors() {
    const box = el("verify-results");
    box.innerHTML = `<p class="muted">Checking Qwen Cloud, Daytona, Nosana and Alook...</p>`;
    try {
      const data = await postJson("/api/sponsors/verify", { alook_url: el("cfg-alook-url").value.trim() || null });
      applySponsorHealth(data.sponsors);
      box.innerHTML =
        `<h3>${data.verified_count} of ${data.total} verified</h3>` +
        data.results
          .map(
            (item) => `
          <div class="step">
            <div class="step-head"><strong>${escapeHtml(item.name)}</strong><span class="status-${escapeHtml(item.status)}">${escapeHtml(item.status)}, ${item.latency_ms} ms</span></div>
            <p>${escapeHtml(item.message)}</p>
            ${item.proof ? `<p>${escapeHtml(item.proof)}</p>` : ""}
            ${item.fix_hint ? `<p class="muted">${escapeHtml(item.fix_hint)}</p>` : ""}
          </div>`
          )
          .join("");
      runSearch();
    } catch {
      box.innerHTML = `<p>The check could not run. Make sure the server is running, then try again.</p>`;
    }
  }

  async function saveThen(next) {
    try {
      await saveSponsorKeys();
      await next();
    } catch {
      showToast("The keys could not be saved");
    }
  }

  // ── Events ─────────────────────────────────────────────────────────────────
  el("search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    document.activeElement.blur(); // closes the example list
    runSearch({ fit: true });
  });
  document.querySelectorAll(".suggestion").forEach((btn) =>
    btn.addEventListener("click", () => {
      el("query-input").value = btn.dataset.query;
      document.activeElement.blur(); // closes the example list
      runSearch({ fit: true });
    })
  );
  // Safari does not focus clicked buttons, which would close the list before the click lands
  document.querySelector(".suggestions").addEventListener("mousedown", (e) => e.preventDefault());

  document.querySelectorAll(".type").forEach((btn) =>
    btn.addEventListener("click", () => {
      const t = btn.dataset.type;
      if (state.activeTypes.has(t)) {
        if (state.activeTypes.size === 1) return showToast("Keep at least one type on");
        state.activeTypes.delete(t);
      } else state.activeTypes.add(t);
      btn.setAttribute("aria-pressed", String(state.activeTypes.has(t)));
      runSearch();
    })
  );

  for (const id of ["field-select", "paid-select", "mode-select", "demo-mode-toggle", "distance-range"]) {
    el(id).addEventListener("change", () => runSearch());
  }
  document.querySelectorAll('[name="sort"]').forEach((r) => r.addEventListener("change", () => runSearch()));
  el("distance-range").addEventListener("input", updateRadius);
  el("location-select").addEventListener("change", (e) => {
    if (e.target.value === "custom") return;
    const [lat, lng] = e.target.value.split(",").map(Number);
    setLocation(lat, lng);
    flyTo([lat, lng], 14);
    runSearch();
  });
  el("reset-filters-btn").addEventListener("click", resetFilters);

  el("view-saved").querySelector("[data-back]").addEventListener("click", goBack);
  el("saved-btn").addEventListener("click", openSaved);
  el("interview-btn").addEventListener("click", () => el("interview-modal").showModal());
  el("trace-btn").addEventListener("click", openTrace);
  el("trace-link").addEventListener("click", openTrace);
  el("keys-btn").addEventListener("click", () => {
    el("keys-modal").showModal();
    loadHealth();
  });
  el("load-sample-interview-btn").addEventListener("click", () => (el("interview-text").value = SAMPLE_INVITE));
  el("parse-interview-btn").addEventListener("click", parseInterview);
  el("save-keys-btn").addEventListener("click", () => saveThen(() => showToast("Keys saved")));
  el("save-verify-btn").addEventListener("click", () => saveThen(verifySponsors));
  el("verify-only-btn").addEventListener("click", verifySponsors);

  document.querySelectorAll("dialog").forEach((d) =>
    d.addEventListener("click", (e) => {
      if (e.target === d || e.target.closest("[data-close]")) d.close();
    })
  );

  const menus = [...document.querySelectorAll("details.menu")];
  document.addEventListener("click", (e) => {
    for (const menu of menus) if (!menu.contains(e.target) || e.target.closest(".menu-item")) menu.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const open = menus.find((menu) => menu.open);
    if (!open) return;
    open.open = false;
    open.querySelector("summary").focus();
  });

  // ── Start ──────────────────────────────────────────────────────────────────
  persistSaved();
  updateRadius();
  loadHealth({ setDemo: true }).then(() => runSearch({ fit: true }));
})();
