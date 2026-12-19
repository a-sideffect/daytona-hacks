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

  const CV_FIELDS = ["Design", "Tech", "Business", "Sustainability", "Media", "Research"];
  const GOOD_FIT = 65;

  function readStoredCv() {
    try {
      return JSON.parse(localStorage.getItem("nextstep_cv"));
    } catch {
      return null;
    }
  }

  const state = {
    lat: HOME[0],
    lng: HOME[1],
    activeTypes: new Set(ALL_TYPES),
    matches: [],
    traces: [],
    searched: false, // true once results answer a typed query, so match scores mean something
    savedIds: new Set(JSON.parse(localStorage.getItem("nextstep_saved") || "[]")),
    selected: null,
    cv: readStoredCv(),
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
            ? `<div class="pin${active ? " is-active" : ""}${state.cv && single.match_score < GOOD_FIT ? " is-weak" : ""}" data-type="${escapeHtml(single.type)}">${icon(single.type)}</div>`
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
        cv: state.cv,
        sort_by: document.querySelector('[name="sort"]:checked').value,
        demo_mode: el("demo-mode-toggle").checked,
      });
      if (seq !== searchSeq) return; // a newer search has started
      state.matches = data.matches || [];
      state.traces = data.traces || [];
      state.searched = Boolean(query || state.cv);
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
    const byMatch = document.querySelector('[name="sort"]:checked').value === "match";
    const good = matches.filter((m) => m.match_score >= GOOD_FIT);
    const rows = (items) => items.map((m) => rowHtml(m, state.searched)).join("");
    if (state.cv && byMatch && good.length < matches.length) {
      const rest = matches.filter((m) => m.match_score < GOOD_FIT);
      el("results-list").innerHTML =
        (good.length
          ? `<h3 class="group-title">Good fits for you (${good.length})</h3>${rows(good)}`
          : `<p class="group-title">No strong fits with these filters. The closest ones are below.</p>`) +
        `<h3 class="group-title">Other opportunities (${rest.length})</h3>${rows(rest)}`;
    } else el("results-list").innerHTML = rows(matches);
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
          ${m.days_left >= 0 ? `<a href="${escapeHtml(deadlineCalendarUrl(m))}" target="_blank" rel="noopener" class="btn">Add deadline to calendar</a>` : ""}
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
            <textarea id="student-profile-input" rows="3" aria-label="Your background" placeholder="Your background, e.g. Year 2 student, built a Figma campus app">${escapeHtml(cvBackground())}</textarea>
            <button id="draft-apply-btn" type="button" class="btn btn-primary">Draft Tailored Application</button>
          </div>
          <div id="draft-output" aria-live="polite"></div>
        </section>

        <section>
          <h3>Invited to an interview?</h3>
          <p class="muted">Put it in your Google Calendar with the details filled in.</p>
          <div class="row"><button id="job-invite-btn" type="button" class="btn">Add invitation</button></div>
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
    el("job-invite-btn").addEventListener("click", () => openInvitation(m));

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

  // ── CV matching ────────────────────────────────────────────────────────────
  const LEVEL_TEXT = { high_school: "Pre-university", undergrad: "Undergraduate", grad: "Postgraduate" };

  function renderCvCard() {
    const { cv } = state;
    el("cv-btn").textContent = cv ? "My CV" : "Upload CV";
    el("cv-card").innerHTML = cv
      ? `<p><strong>Matched to your CV</strong><br>${escapeHtml(
          [cv.fields.join(" and "), LEVEL_TEXT[cv.education_level], cv.year && cv.education_level !== "grad" ? `Year ${cv.year}` : "", `${cv.skills.length} skills`]
            .filter(Boolean)
            .join(", ")
        )}</p><button type="button" class="btn">Edit</button>`
      : `<p><strong>Find jobs that fit you</strong><br>Upload your CV to rank them by how well you match</p><button type="button" class="btn btn-primary">Upload CV</button>`;
    el("cv-card").querySelector("button").addEventListener("click", openCv);
  }

  function setCvStatus(text) {
    el("cv-status").textContent = text;
    el("cv-status").hidden = !text;
  }

  const chipHtml = (name, on) =>
    `<label class="chip"><input type="checkbox" value="${escapeHtml(name)}"${on ? " checked" : ""} /><span>${escapeHtml(name)}</span></label>`;

  function fillCvForm(cv) {
    el("cv-form").hidden = !cv;
    el("cv-drop-title").textContent = cv ? "Use a different CV" : "Choose your CV or drop it here";
    if (!cv) return;
    el("cv-level").value = cv.education_level || "";
    el("cv-year").value = cv.year || "";
    el("cv-fields").innerHTML = CV_FIELDS.map((f) => chipHtml(f, cv.fields.includes(f))).join("");
    el("cv-skills").innerHTML = cv.skills.map((s) => chipHtml(s, true)).join("") || `<p class="muted">None found yet. Add yours below.</p>`;
  }

  let skillNames = null;

  async function loadSkillNames() {
    try {
      skillNames ??= await fetch("/api/cv/skills").then((r) => r.json());
    } catch {
      return;
    }
    const shown = new Set([...el("cv-skills").querySelectorAll("input")].map((i) => i.value));
    el("cv-add-skill").innerHTML =
      `<option value="">Add a skill we missed</option>` +
      skillNames.filter((s) => !shown.has(s)).map((s) => `<option>${escapeHtml(s)}</option>`).join("");
  }

  function openCv() {
    setCvStatus("");
    fillCvForm(state.cv);
    el("cv-remove").hidden = !state.cv;
    loadSkillNames();
    el("cv-modal").showModal();
  }

  async function uploadCv(file) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) return setCvStatus("This file is larger than 5 MB. Please upload a smaller one.");
    setCvStatus("Reading your CV...");
    try {
      const res = await fetch("/api/cv", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
      const data = await res.json();
      if (!res.ok) return setCvStatus(typeof data.detail === "string" ? data.detail : "This file could not be read.");
      fillCvForm(data);
      loadSkillNames();
      setCvStatus("Here is what we found. Correct anything that looks wrong.");
    } catch (err) {
      console.error(err);
      setCvStatus("Your CV could not be uploaded. Check that the server is running, then try again.");
    } finally {
      el("cv-file").value = ""; // lets the same file be chosen again
    }
  }

  function useCv(cv) {
    state.cv = cv;
    if (cv) localStorage.setItem("nextstep_cv", JSON.stringify(cv));
    else localStorage.removeItem("nextstep_cv");
    renderCvCard();
    el("cv-modal").close();
    document.querySelector('[name="sort"][value="match"]').checked = true;
    runSearch({ fit: true });
  }

  function saveCvForm(e) {
    e.preventDefault();
    const ticked = (id) => [...el(id).querySelectorAll("input:checked")].map((i) => i.value);
    useCv({
      skills: ticked("cv-skills"),
      fields: ticked("cv-fields"),
      education_level: el("cv-level").value || null,
      year: Number(el("cv-year").value) || null,
    });
  }

  // A starting point for the application draft. The student sees and edits it before it is used.
  function cvBackground() {
    const { cv } = state;
    if (!cv) return "";
    const study = { high_school: "pre-university student", undergrad: "undergraduate", grad: "postgraduate" }[cv.education_level] || "student";
    const year = cv.year && cv.education_level === "undergrad" ? `Year ${cv.year} ` : "";
    const skills = cv.skills.slice(0, 6).join(", ");
    return `I am a ${year}${study}${cv.fields.length ? ` with a background in ${cv.fields.join(" and ").toLowerCase()}` : ""}.${skills ? ` My skills include ${skills}.` : ""}`;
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
  const EVENT_TIMEZONE = "Asia/Singapore";
  let eventExtras = { company: "", role: "", prep_tips: [] };

  // Opens a prefilled Google Calendar event. The student presses Save there, so no account access is needed.
  function googleCalendarUrl({ title, dates, details = "", location = "" }) {
    const params = new URLSearchParams({ action: "TEMPLATE", text: title, dates, ctz: EVENT_TIMEZONE, details, location });
    return `https://calendar.google.com/calendar/render?${params.toString().replaceAll("+", "%20")}`;
  }

  function deadlineCalendarUrl(m) {
    const next = new Date(`${m.deadline}T00:00:00Z`);
    next.setUTCDate(next.getUTCDate() + 1);
    const compact = (iso) => iso.replaceAll("-", "");
    return googleCalendarUrl({
      title: `Apply by today: ${m.title}, ${m.organization}`,
      dates: `${compact(m.deadline)}/${compact(next.toISOString().slice(0, 10))}`,
      details: `${m.how_to_apply}\n\n${m.apply_url}`,
    });
  }

  function setEventStatus(text) {
    el("interview-status").textContent = text;
    el("interview-status").hidden = !text;
  }

  function fillEvent({ title = "", date = "", start = "", end = "", place = "", company = "", role = "", tips = [] } = {}) {
    el("event-title").value = title;
    el("event-date").value = date;
    el("event-start").value = start;
    el("event-end").value = end;
    el("event-place").value = place;
    eventExtras = { company, role, prep_tips: tips };
    el("event-tips").innerHTML = tips.length ? `<h3>Prepare</h3>${listHtml(tips)}` : "";
  }

  function openInvitation(m) {
    el("interview-text").value = "";
    setEventStatus("");
    fillEvent(m ? { title: `Interview: ${m.title} @ ${m.organization}`, company: m.organization, role: m.title } : {});
    el("interview-modal").showModal();
  }

  // Returns the event in the form, or null after pointing out what is missing
  function readEvent() {
    const end = el("event-end");
    end.setCustomValidity(end.value && end.value <= el("event-start").value ? "The end time must be after the start time" : "");
    if (!el("event-form").reportValidity()) return null;
    return {
      ...eventExtras,
      title: el("event-title").value.trim(),
      date: el("event-date").value,
      start_time: el("event-start").value,
      end_time: end.value,
      timezone: EVENT_TIMEZONE,
      location_or_link: el("event-place").value.trim(),
    };
  }

  function addToGoogle(e) {
    e.preventDefault();
    const ev = readEvent();
    if (!ev) return;
    const stamp = (time) => `${ev.date.replaceAll("-", "")}T${time.replace(":", "")}00`;
    const url = googleCalendarUrl({
      title: ev.title,
      dates: `${stamp(ev.start_time)}/${stamp(ev.end_time)}`,
      details: ev.prep_tips.length ? `Prep tips:\n- ${ev.prep_tips.join("\n- ")}` : "",
      location: ev.location_or_link,
    });
    window.open(url, "_blank", "noopener");
    showToast("Press Save in Google Calendar to finish");
  }

  async function downloadIcs() {
    const ev = readEvent();
    if (!ev) return;
    try {
      const res = await fetch("/api/calendar.ics", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ev),
      });
      if (!res.ok) throw new Error(`calendar.ics returned ${res.status}`);
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = "nextstep-interview.ics";
      a.click();
      URL.revokeObjectURL(url);
      showToast("Calendar file downloaded with a 30-minute reminder");
    } catch (err) {
      console.error(err);
      showToast("The calendar file could not be created");
    }
  }

  async function previewReminder() {
    const ev = readEvent();
    if (!ev) return;
    const text = `${ev.title}, ${dateText(ev.date)} at ${ev.start_time}`;
    if ("Notification" in window && Notification.permission === "default") await Notification.requestPermission();
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification("Interview reminder (preview)", { body: text });
    }
    showToast(`Preview: ${text}`);
  }

  async function parseInterview() {
    const text = el("interview-text").value.trim();
    if (!text) {
      el("interview-text").focus();
      setEventStatus("Paste an invitation first, or type the details below.");
      return;
    }
    const btn = el("parse-interview-btn");
    btn.disabled = true;
    setEventStatus("Reading the invitation...");
    try {
      const { event: ev } = await postJson("/api/parse-interview", { text, demo_mode: el("demo-mode-toggle").checked });
      const missing = ev.needs_check || [];
      const noTime = missing.includes("start_time");
      fillEvent({
        title: ev.title,
        date: missing.includes("date") ? "" : ev.date,
        start: noTime ? "" : ev.start_time,
        end: noTime ? "" : ev.end_time,
        place: ev.location_or_link,
        company: ev.company,
        role: ev.role,
        tips: ev.prep_tips || [],
      });
      const names = [missing.includes("date") && "date", noTime && "time"].filter(Boolean).join(" or ");
      setEventStatus(
        names ? `We couldn't find a ${names} in this message. Please fill it in below.` : "Check these details before you add them."
      );
    } catch {
      setEventStatus("The invitation could not be read. You can type the details below instead.");
    } finally {
      btn.disabled = false;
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
  el("cv-btn").addEventListener("click", openCv);
  el("cv-file").addEventListener("change", (e) => uploadCv(e.target.files[0]));
  el("cv-form").addEventListener("submit", saveCvForm);
  el("cv-remove").addEventListener("click", () => useCv(null));
  el("cv-add-skill").addEventListener("change", (e) => {
    if (!e.target.value) return;
    el("cv-skills").querySelector("p")?.remove();
    el("cv-skills").insertAdjacentHTML("beforeend", chipHtml(e.target.value, true));
    e.target.selectedOptions[0].remove();
    e.target.value = "";
  });
  for (const type of ["dragenter", "dragover", "dragleave", "drop"]) {
    el("cv-drop").addEventListener(type, (e) => {
      e.preventDefault();
      el("cv-drop").classList.toggle("is-over", type === "dragenter" || type === "dragover");
      if (type === "drop") uploadCv(e.dataTransfer.files[0]);
    });
  }
  el("saved-btn").addEventListener("click", openSaved);
  el("interview-btn").addEventListener("click", () => openInvitation());
  el("trace-btn").addEventListener("click", openTrace);
  el("trace-link").addEventListener("click", openTrace);
  el("keys-btn").addEventListener("click", () => {
    el("keys-modal").showModal();
    loadHealth();
  });
  el("load-sample-interview-btn").addEventListener("click", () => (el("interview-text").value = SAMPLE_INVITE));
  el("parse-interview-btn").addEventListener("click", parseInterview);
  el("event-form").addEventListener("submit", addToGoogle);
  el("download-ics-btn").addEventListener("click", downloadIcs);
  el("notify-btn").addEventListener("click", previewReminder);
  for (const id of ["event-start", "event-end"]) el(id).addEventListener("input", () => el("event-end").setCustomValidity(""));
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
  renderCvCard();
  updateRadius();
  loadHealth({ setDemo: true }).then(() => runSearch({ fit: true }));
})();
