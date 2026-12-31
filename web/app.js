/* CarePulse Clinic Workspace & AI Evaluation Studio */

const state = {
  clinic: null,
  activeView: "dashboard",
  flowStep: "30m",
  globalQuery: "",
  attnQuery: "",
  labLoaded: false,
};

const VIEW_TITLES = {
  dashboard: "Dashboard",
  patients: "Patients",
  appointments: "Appointments",
  doctors: "Doctors",
  departments: "Departments",
  lab: "Algorithm & AI Lab",
};

function minutesToHHMM(m) {
  const total = 9 * 60 + m;
  const hh = String(Math.floor(total / 60)).padStart(2, "0");
  const mm = String(total % 60).padStart(2, "0");
  return `${hh}:${mm}`;
}

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.hidden = true;
  }, 2800);
}

async function apiJson(url, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || `Request failed (${res.status})`);
  }
  return res.json();
}

/* Smooth SVG Cubic Bezier Hourly Flow Chart */
function renderFlowSvg(points) {
  const box = document.getElementById("flow-chart-box");
  if (!points || points.length === 0) {
    box.innerHTML = "";
    return;
  }

  const w = 640;
  const h = 210;
  const padL = 32;
  const padR = 16;
  const padT = 18;
  const padB = 28;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;

  const maxVal = Math.max(4, ...points.map((p) => p.count)) + 1;
  const coords = points.map((p, i) => {
    const x = padL + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
    const y = padT + plotH - (p.count / maxVal) * plotH;
    return { x, y, label: p.label, count: p.count };
  });

  // Catmull-Rom to Cubic Bezier smoothing
  let pathD = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i++) {
    const p0 = coords[Math.max(0, i - 1)];
    const p1 = coords[i];
    const p2 = coords[i + 1];
    const p3 = coords[Math.min(coords.length - 1, i + 2)];
    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = Math.min(padT + plotH, Math.max(padT, p1.y + (p2.y - p0.y) / 6));
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = Math.min(padT + plotH, Math.max(padT, p2.y - (p3.y - p1.y) / 6));
    pathD += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  }

  const baseY = padT + plotH;
  const areaD = `${pathD} L ${coords[coords.length - 1].x.toFixed(1)} ${baseY} L ${coords[0].x.toFixed(1)} ${baseY} Z`;

  // Peak marker
  let peak = coords[0];
  for (const c of coords) {
    if (c.count > peak.count) peak = c;
  }

  let gridHtml = "";
  const ySteps = 4;
  for (let s = 0; s <= ySteps; s++) {
    const val = Math.round((maxVal / ySteps) * s);
    const gy = padT + plotH - (s / ySteps) * plotH;
    gridHtml += `<line x1="${padL}" y1="${gy.toFixed(1)}" x2="${w - padR}" y2="${gy.toFixed(1)}" stroke="#f1f5f9" stroke-width="1"/>`;
    gridHtml += `<text x="${padL - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-size="10.5">${val}</text>`;
  }

  const labelStride = Math.max(1, Math.ceil(coords.length / 8));
  let xLabelsHtml = "";
  coords.forEach((c, idx) => {
    if (idx % labelStride === 0 || idx === coords.length - 1) {
      xLabelsHtml += `<text x="${c.x.toFixed(1)}" y="${h - 6}" text-anchor="middle" fill="#94a3b8" font-size="10.5">${esc(c.label)}</text>`;
    }
  });

  box.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Hourly appointment load curve">
      <defs>
        <linearGradient id="flowGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#6366f1" stop-opacity="0.42"/>
          <stop offset="100%" stop-color="#6366f1" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      ${gridHtml}
      <path d="${areaD}" fill="url(#flowGrad)"/>
      <path d="${pathD}" fill="none" stroke="#5b5bd6" stroke-width="2.2" stroke-linecap="round"/>
      <line x1="${peak.x.toFixed(1)}" y1="${peak.y.toFixed(1)}" x2="${peak.x.toFixed(1)}" y2="${baseY}" stroke="#5b5bd6" stroke-width="1.3" stroke-opacity="0.7"/>
      <circle cx="${peak.x.toFixed(1)}" cy="${peak.y.toFixed(1)}" r="4.2" fill="#5b5bd6" stroke="#ffffff" stroke-width="1.5"/>
      ${xLabelsHtml}
    </svg>
  `;
}

function matchesFilter(text, q) {
  if (!q) return true;
  return text.toLowerCase().includes(q);
}

function renderAll() {
  const data = state.clinic;
  if (!data) return;

  // Proposal Banner
  const banner = document.getElementById("proposal-banner");
  const listEl = document.getElementById("proposal-list");
  if (data.pending_proposal) {
    banner.hidden = false;
    listEl.innerHTML = data.pending_proposal.lines.map((l) => `<li>${esc(l)}</li>`).join("");
  } else {
    banner.hidden = true;
    listEl.innerHTML = "";
  }

  // KPIs
  const k = data.kpis;
  document.getElementById("kpi-scheduled").textContent = k.scheduled;
  document.getElementById("kpi-scheduled-sub").textContent = `Out of ${k.total_requests} requests today`;
  document.getElementById("kpi-open-slots").textContent = k.open_slots;
  document.getElementById("kpi-open-slots-sub").textContent = `Out of ${k.total_slots} total clinic slots`;
  document.getElementById("kpi-doctors").textContent = k.doctors_on_duty;
  document.getElementById("kpi-urgent").textContent = k.urgent_cases + k.waitlist_count;
  document.getElementById("kpi-urgent-sub").textContent = `${k.urgent_cases} urgent · ${k.waitlist_count} on waiting list`;
  document.getElementById("dash-wait-note").textContent = `Mean patient wait: ${k.avg_wait_min} min`;

  // Chart
  renderFlowSvg(data.flow[state.flowStep] || data.flow["30m"]);

  // Dashboard Departments
  document.getElementById("dash-dept-tbody").innerHTML = data.departments
    .map(
      (d) => `
      <tr>
        <td class="cell-strong">${esc(d.department)}</td>
        <td>${d.total_slots}</td>
        <td>${d.booked}</td>
        <td>${d.available}</td>
      </tr>`
    )
    .join("");

  // Dashboard Patients Requiring Attention (Emergency, Priority, or Waiting List)
  const combinedQuery = (state.attnQuery || state.globalQuery).trim().toLowerCase();
  const attnRows = data.patients.filter(
    (p) =>
      (p.is_waiting || p.priority <= 2) &&
      matchesFilter(`${p.patient_name} ${p.id} ${p.location} ${p.alert}`, combinedQuery)
  );
  document.getElementById("dash-attn-tbody").innerHTML =
    attnRows.length === 0
      ? `<tr><td colspan="7" class="empty-cell">No priority or waiting patients match filter.</td></tr>`
      : attnRows
          .slice(0, 10)
          .map(
            (p) => `
          <tr>
            <td><span class="prio-${p.priority}">${esc(p.priority_label)}</span></td>
            <td>${esc(p.id)}</td>
            <td class="cell-strong">${esc(p.patient_name)}</td>
            <td>${esc(p.location)}</td>
            <td>${esc(p.alert)}</td>
            <td>${esc(p.wait_label)}</td>
            <td>
              <button type="button" class="action-link" data-cancel-id="${esc(p.id)}">${p.is_waiting ? "Delete" : "Cancel"}</button>
            </td>
          </tr>`
          )
          .join("");

  // Dashboard Upcoming Appointments (Full-width stacked card below Patients Requiring Attention)
  const q = state.globalQuery.trim().toLowerCase();
  const upcoming = data.appointments.filter((a) =>
    matchesFilter(`${a.patient_name} ${a.doctor_name} ${a.service} ${a.department}`, q)
  );
  document.getElementById("dash-upcoming-tbody").innerHTML =
    upcoming.length === 0
      ? `<tr><td colspan="6" class="empty-cell">No matching appointments.</td></tr>`
      : upcoming
          .slice(0, 10)
          .map((a) => {
            const cls =
              a.status === "Urgent Slot"
                ? "st-urgent"
                : a.status === "Confirmed"
                ? "st-confirmed"
                : "st-scheduled";
            return `
            <tr>
              <td class="cell-strong">${esc(a.patient_name)}</td>
              <td>${esc(a.service)}</td>
              <td>${esc(a.department)}</td>
              <td>${esc(a.doctor_name)}</td>
              <td>${esc(a.range_ampm)}</td>
              <td><span class="${cls}">${esc(a.status)}</span></td>
            </tr>`;
          })
          .join("");

  // View 2: Full Patients Directory (with Delete/Cancel saved directly to SQLite)
  const filteredPatients = data.patients.filter((p) =>
    matchesFilter(`${p.patient_name} ${p.id} ${p.department} ${p.service}`, q)
  );
  document.getElementById("patients-count-badge").textContent = `${filteredPatients.length} patients`;
  document.getElementById("patients-full-tbody").innerHTML = filteredPatients
    .map(
      (p) => `
      <tr>
        <td><span class="prio-${p.priority}">${esc(p.priority_label)}</span></td>
        <td>${esc(p.id)}</td>
        <td class="cell-strong">${esc(p.patient_name)}</td>
        <td>${esc(p.department)}</td>
        <td>${esc(p.window_ampm)}</td>
        <td>${esc(p.location)}</td>
        <td>${esc(p.wait_label)}</td>
        <td><button type="button" class="action-link" data-cancel-id="${esc(p.id)}">Delete</button></td>
      </tr>`
    )
    .join("");

  // Sync active dataset badge & 9-dataset visual grid in AI Lab
  const activeBadge = document.getElementById("active-clinic-dataset-badge");
  if (activeBadge && data.scenario_name) {
    activeBadge.textContent = `Active in Portal: ${data.scenario_name}`;
  }
  const portalShiftSel = document.getElementById("clinic-portal-shift");
  if (portalShiftSel && data.active_shift && !state._userPickedDs) {
    portalShiftSel.value = data.active_shift;
  }
  const wholeDaySel = document.getElementById("clinic-whole-day-size");
  if (wholeDaySel && data.active_size && !state._userPickedDs) {
    wholeDaySel.value = data.active_size;
  }
  renderNineDatasetsGrid(data);

  // View 3: Appointments Timeline & Table
  renderTimeline(data);
  document.getElementById("appts-full-tbody").innerHTML = upcoming
    .map(
      (a) => `
      <tr>
        <td class="cell-strong">${esc(a.range_ampm)}</td>
        <td class="cell-strong">${esc(a.patient_name)}</td>
        <td><span class="prio-${a.priority}">${esc(a.priority_label)}</span></td>
        <td>${esc(a.service)}</td>
        <td>${esc(a.doctor_name)}</td>
        <td>${esc(a.department)}</td>
        <td>${a.wait_min} min</td>
        <td><button type="button" class="action-link" data-cancel-id="${esc(a.request_id)}">Cancel</button></td>
      </tr>`
    )
    .join("");

  // View 4: Doctors & Early Leave Dropdown
  document.getElementById("doctors-tbody").innerHTML = data.doctors
    .map(
      (d) => `
      <tr>
        <td class="cell-strong">${esc(d.name)}</td>
        <td>${esc(d.department)}</td>
        <td>${esc(d.shift_label)}</td>
        <td>${d.booked_count}</td>
        <td>${d.open_slots}</td>
        <td><a href="/api/export.ics?doctor_id=${encodeURIComponent(d.id)}" class="link-btn" download>Export .ics</a></td>
      </tr>`
    )
    .join("");

  const leaveSel = document.getElementById("leave-doctor-select");
  const prevDoc = leaveSel.value;
  leaveSel.innerHTML = data.doctors
    .map((d) => `<option value="${esc(d.id)}">${esc(d.name)} (${esc(d.department)})</option>`)
    .join("");
  if (prevDoc && data.doctors.some((d) => d.id === prevDoc)) leaveSel.value = prevDoc;

  // View 5: Department Cards
  document.getElementById("dept-cards-grid").innerHTML = data.departments
    .map((d) => {
      const pct = d.total_slots > 0 ? Math.min(100, Math.round((d.booked / d.total_slots) * 100)) : 0;
      return `
        <article class="card">
          <div class="card-header">
            <h2 class="card-title">${esc(d.department)}</h2>
            <span class="badge-neutral">${d.doctors_count} doctor${d.doctors_count > 1 ? "s" : ""}</span>
          </div>
          <div class="kpi-value">${d.booked} / ${d.total_slots} <small style="font-size:13px;font-weight:500;color:#64748b">slots booked</small></div>
          <div class="meter-track"><div class="meter-fill" style="inline-size:${pct}%"></div></div>
          <p class="muted-p" style="margin:0">${d.available} open slots remaining (${pct}% occupancy)</p>
        </article>`;
    })
    .join("");

  // Populate Booking Modal Service Dropdown once
  const svcSel = document.getElementById("book-service");
  if (svcSel.options.length === 0 && data.services) {
    svcSel.innerHTML = data.services
      .map((s) => `<option value="${s.index}">${esc(s.name)} (${s.duration} min · ${esc(s.department)})</option>`)
      .join("");
  }
}

function renderNineDatasetsGrid(data) {
  const grid = document.getElementById("nine-datasets-grid");
  if (!grid || !data.datasets) return;
  const selShift = document.getElementById("clinic-portal-shift").value;
  const selSize = document.getElementById("clinic-whole-day-size").value;
  const selKey = `${selShift}_${selSize}`;

  grid.innerHTML = data.datasets
    .map((ds) => {
      const isActivePortal = ds.key === data.scenario_name;
      const isSelected = ds.key === selKey;
      const tag = isActivePortal ? "Active" : ds.size.toUpperCase();
      return `
        <button type="button" class="ds-tile ${isSelected ? "is-selected" : ""}" data-ds-shift="${esc(ds.shift)}" data-ds-size="${esc(ds.size)}">
          <div class="ds-tile-top">
            <span>${esc(ds.shift_label.split(" (")[0])} · ${esc(ds.size.charAt(0).toUpperCase() + ds.size.slice(1))}</span>
            <span class="badge-neutral">${esc(tag)}</span>
          </div>
          <div class="ds-tile-sub">${ds.doctors_count} doctors · ${ds.requests_count} patient requests (<code>${esc(ds.key)}</code>)</div>
        </button>`;
    })
    .join("");
}

function renderTimeline(data) {
  const container = document.getElementById("timeline-container");
  const horizon = data.horizon_minutes || 180;
  // Scale track width with clinic day length so 15-20 min blocks always have room to breathe
  const minTrackPx = Math.max(760, Math.round(horizon * 2.85));
  const ticks = [];
  for (let t = 0; t <= horizon; t += 30) {
    ticks.push(`<span>${minutesToHHMM(t)}</span>`);
  }

  const rowsHtml = data.doctors
    .map((doc) => {
      const shiftLeft = ((doc.shift_start / horizon) * 100).toFixed(2);
      const shiftWidth = (((doc.shift_end - doc.shift_start) / horizon) * 100).toFixed(2);
      const docAppts = data.appointments.filter((a) => a.doctor_id === doc.id);
      const blocks = docAppts
        .map((a) => {
          const left = ((a.start / horizon) * 100).toFixed(2);
          const rawWidth = ((a.end - a.start) / horizon) * 100;
          const width = Math.max(1.8, rawWidth).toFixed(2);
          const estPx = (rawWidth / 100) * (minTrackPx - 166);
          const parts = a.patient_name.trim().split(/\s+/);
          const initials = parts.map((p) => p[0]).join("").toUpperCase();
          const label = estPx >= 46 ? parts[0] : estPx >= 24 ? initials : "";
          return `<div class="tl-block tl-p${a.priority}" style="inset-inline-start:${left}%;inline-size:${width}%" title="${esc(a.patient_name)} (${esc(a.range_ampm)} · ${esc(a.service)})">${esc(label)}</div>`;
        })
        .join("");

      return `
        <div class="tl-row">
          <div class="tl-doc">${esc(doc.name)}<small>${esc(doc.department)}</small></div>
          <div class="tl-track">
            <div class="tl-shift" style="inset-inline-start:${shiftLeft}%;inline-size:${shiftWidth}%"></div>
            ${blocks}
          </div>
        </div>`;
    })
    .join("");

  container.innerHTML = `<div class="tl-inner" style="min-inline-size:${minTrackPx}px"><div class="tl-axis">${ticks.join("")}</div>${rowsHtml}</div>`;
}

function switchView(viewName) {
  state.activeView = viewName;
  document.getElementById("topbar-view-title").textContent = VIEW_TITLES[viewName] || "Dashboard";
  document.getElementById("clinic-hero").hidden = viewName === "lab";

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === viewName);
  });

  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.hidden = sec.id !== `view-${viewName}`;
  });

  if (viewName === "lab" && !state.labLoaded) {
    loadLabBenchmarks();
  }
}

/* AI Evaluation Lab Loaders */
async function loadLabBenchmarks() {
  try {
    const data = await apiJson("/api/lab/benchmarks");
    state.labLoaded = true;
    renderLabBenchmarks(data);
  } catch (err) {
    showToast("Could not load benchmarks.");
  }
}

function renderLabBenchmarks(data) {
  const sTbody = document.getElementById("bench-solver-tbody");
  sTbody.innerHTML = (data.solver_summary || [])
    .map(
      (r) => `
      <tr>
        <td class="cell-strong">${esc(r.dataset || `${r.shift}_${r.size}`)}</td>
        <td><code>${esc(r.method)}</code></td>
        <td>${r.served ?? "—"}/${r.total ?? "—"}</td>
        <td>${r.missed}</td>
        <td>${r.urgent_missed}</td>
        <td>${r.avg_wait_min}m</td>
        <td>${r.solve_time_ms}</td>
      </tr>`
    )
    .join("");

  const rTbody = document.getElementById("bench-repair-tbody");
  rTbody.innerHTML = (data.repair_summary || [])
    .map(
      (r) => `
      <tr>
        <td><code>${esc(r.strategy)}</code></td>
        <td>${r.missed}</td>
        <td>${r.moves}</td>
        <td>${r.minutes_shifted}</td>
        <td>${r.nodes}</td>
        <td>${r.solve_time_ms}</td>
      </tr>`
    )
    .join("");

  const peasDl = document.getElementById("peas-dl");
  peasDl.innerHTML = Object.entries(data.peas || {})
    .map(([k, v]) => `<div class="peas-item"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`)
    .join("");
}

function populateBookingTimes() {
  const ear = document.getElementById("book-earliest");
  const lat = document.getElementById("book-latest");
  const opts = [];
  for (let m = 0; m <= 480; m += 15) {
    const val = minutesToHHMM(m);
    opts.push(`<option value="${val}">${val}</option>`);
  }
  ear.innerHTML = opts.slice(0, -1).join("");
  lat.innerHTML = opts.slice(1).join("");
  ear.value = "09:30";
  lat.value = "12:00";
}

function setupDialogLightDismissFallback(dialog) {
  // Mandatory fallback from Modern Web Guidance for browsers without native closedby="any"
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    dialog.addEventListener("click", (event) => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      const inside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!inside) dialog.close();
    });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  populateBookingTimes();
  const bookDialog = document.getElementById("book-dialog");
  setupDialogLightDismissFallback(bookDialog);

  // Sidebar Navigation
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.getElementById("topbar-lab-jump").addEventListener("click", () => switchView("lab"));
  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.jump));
  });

  // Flow interval switcher
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      state.flowStep = btn.dataset.flow;
      renderAll();
    });
  });

  // Live search inputs
  document.getElementById("global-search").addEventListener("input", (e) => {
    state.globalQuery = e.target.value;
    renderAll();
  });
  document.getElementById("attn-search").addEventListener("input", (e) => {
    state.attnQuery = e.target.value;
    renderAll();
  });

  // Display current clinic date in the header badge & wire Reset Clinic Day
  const dateLabel = document.getElementById("clinic-date-label");
  if (dateLabel) {
    dateLabel.textContent = new Date().toLocaleDateString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  }

  document.getElementById("reset-day-btn").addEventListener("click", async () => {
    const activeShift = (state.clinic && state.clinic.active_shift) || "full_day";
    const activeSize = (state.clinic && state.clinic.active_size) || "medium";
    showToast("Resetting clinic schedule...");
    state.clinic = await apiJson("/api/session", "POST", { shift: activeShift, size: activeSize, solver: "cpsat" });
    renderAll();
    showToast("Clinic schedule reset.");
  });

  // Modal Open / Close / Submit
  document.getElementById("open-book-modal-btn").addEventListener("click", () => {
    bookDialog.showModal();
  });
  document.getElementById("book-cancel-btn").addEventListener("click", () => {
    bookDialog.close("cancel");
  });
  bookDialog.addEventListener("close", () => {
    bookDialog.returnValue = "";
  });

  document.getElementById("book-patient-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      patient_name: document.getElementById("book-name").value,
      service_index: Number(document.getElementById("book-service").value),
      priority: Number(document.getElementById("book-priority").value),
      earliest: document.getElementById("book-earliest").value,
      latest: document.getElementById("book-latest").value,
    };
    const res = await apiJson("/api/book", "POST", payload);
    state.clinic = res;
    document.getElementById("book-name").value = "";
    bookDialog.close();
    renderAll();
    showToast(res.saved_message || "Patient added and saved.");
  });

  // Delete / Cancel Patient Delegation (saves immediately to SQLite)
  document.getElementById("main-content").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-cancel-id]");
    if (!btn) return;
    const reqId = btn.dataset.cancelId;
    const res = await apiJson("/api/cancel", "POST", { request_id: reqId });
    state.clinic = res;
    renderAll();
    showToast(res.saved_message || `Deleted ${reqId} and saved schedule.`);
  });

  // Doctor Early Leave Form
  document.getElementById("doctor-leave-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const docId = document.getElementById("leave-doctor-select").value;
    const fromTime = document.getElementById("leave-time-select").value;
    state.clinic = await apiJson("/api/doctor-leave", "POST", { doctor_id: docId, from_hhmm: fromTime });
    renderAll();
    showToast("Reassignment proposed — confirm above to apply.");
  });

  // Approve / Discard / Undo
  document.getElementById("approve-proposal-btn").addEventListener("click", async () => {
    state.clinic = await apiJson("/api/proposal/approve", "POST");
    renderAll();
    showToast("Schedule updated.");
  });
  document.getElementById("discard-proposal-btn").addEventListener("click", async () => {
    state.clinic = await apiJson("/api/proposal/discard", "POST");
    renderAll();
    showToast("Changes discarded.");
  });

  async function triggerUndo() {
    const res = await apiJson("/api/undo", "POST");
    state.clinic = res;
    renderAll();
    showToast(res.undone ? "Restored previous schedule." : "Already at initial schedule.");
  }
  document.getElementById("topbar-undo-btn").addEventListener("click", triggerUndo);
  document.getElementById("sidebar-undo-btn").addEventListener("click", triggerUndo);

  // AI Lab: Click any of the 9 dataset tiles to sync all Shift + Size selectors
  document.getElementById("nine-datasets-grid").addEventListener("click", (e) => {
    const tile = e.target.closest("[data-ds-shift]");
    if (!tile) return;
    const sh = tile.dataset.dsShift;
    const sz = tile.dataset.dsSize;
    state._userPickedDs = true;
    document.getElementById("clinic-portal-shift").value = sh;
    document.getElementById("clinic-whole-day-size").value = sz;
    document.getElementById("lab-shift").value = sh;
    document.getElementById("lab-size").value = sz;
    document.getElementById("lab-repair-shift").value = sh;
    document.getElementById("lab-repair-size").value = sz;
    renderNineDatasetsGrid(state.clinic);
  });

  document.getElementById("clinic-portal-shift").addEventListener("change", () => {
    state._userPickedDs = true;
    renderNineDatasetsGrid(state.clinic);
  });
  document.getElementById("clinic-whole-day-size").addEventListener("change", () => {
    state._userPickedDs = true;
    renderNineDatasetsGrid(state.clinic);
  });

  // AI Lab: Load Selected Dataset (any of the 9 Shift x Size variations) into Clinic Portal
  document.getElementById("lab-clinic-size-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sh = document.getElementById("clinic-portal-shift").value;
    const sz = document.getElementById("clinic-whole-day-size").value;
    const solver = document.getElementById("clinic-whole-day-solver").value;
    showToast(`Loading ${sh}_${sz} into Clinic Portal...`);
    state._userPickedDs = false;
    state.clinic = await apiJson("/api/session", "POST", { shift: sh, size: sz, solver });
    renderAll();
    showToast(`Loaded ${sh}_${sz} (${solver}) into Clinic Portal.`);
  });

  // AI Lab Live Forms (9 Static Datasets: Shift x Size)
  document.getElementById("lab-solver-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("run-solvers-btn");
    btn.disabled = true;
    btn.textContent = "Running...";
    try {
      const data = await apiJson("/api/lab/compare-solvers", "POST", {
        shift: document.getElementById("lab-shift").value,
        size: document.getElementById("lab-size").value,
        time_limit: Number(document.getElementById("lab-limit").value),
      });
      document.getElementById("lab-solvers-tbody").innerHTML = data.rows
        .map(
          (r) => `
          <tr>
            <td class="cell-strong">${esc(r.algorithm)}</td>
            <td>${r.served} / ${r.total}</td>
            <td>${r.missed}</td>
            <td>${r.urgent_missed}</td>
            <td>${r.avg_wait_min}m</td>
            <td>${r.urgent_avg_wait_min}m</td>
            <td>${r.nodes}</td>
            <td>${r.solve_time_ms}</td>
            <td><span class="st-confirmed">${r.valid ? "PASS" : "FAIL"}</span></td>
          </tr>`
        )
        .join("");
      const abl = document.getElementById("lab-ablation-note");
      abl.hidden = false;
      abl.textContent = `Dataset ${data.dataset} — MRV + Forward Checking Ablation (12-request slice): With MRV+FC = ${data.ablation.with_mrv_fc_nodes} nodes vs Plain Backtracking = ${data.ablation.without_mrv_fc_nodes} nodes.`;
    } finally {
      btn.disabled = false;
      btn.textContent = "Compare Solvers";
    }
  });

  document.getElementById("lab-repair-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("run-repair-btn");
    btn.disabled = true;
    btn.textContent = "Simulating...";
    try {
      const data = await apiJson("/api/lab/compare-repair", "POST", {
        shift: document.getElementById("lab-repair-shift").value,
        size: document.getElementById("lab-repair-size").value,
      });
      const note = document.getElementById("lab-cancel-note");
      note.hidden = false;
      note.textContent = `Dataset ${data.dataset} — Cancelled appointment: ${data.cancelled}`;
      document.getElementById("lab-repair-tbody").innerHTML = data.rows
        .map(
          (r) => `
          <tr>
            <td class="cell-strong">${esc(r.strategy)}</td>
            <td>${r.served}</td>
            <td>${r.missed}</td>
            <td>${r.moves}</td>
            <td>${r.minutes_shifted}m</td>
            <td>${r.nodes}</td>
            <td>${r.solve_time_ms}</td>
          </tr>`
        )
        .join("");
    } finally {
      btn.disabled = false;
      btn.textContent = "Simulate Cancellation";
    }
  });

  document.getElementById("refresh-benchmarks-btn").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Running 9-dataset benchmark...";
    try {
      const data = await apiJson("/api/lab/benchmarks/run", "POST");
      renderLabBenchmarks(data);
      document.querySelectorAll(".bench-img").forEach((img) => {
        const base = img.src.split("?")[0];
        img.src = `${base}?t=${Date.now()}`;
      });
      showToast("9-dataset benchmarks refreshed.");
    } finally {
      btn.disabled = false;
      btn.textContent = "Re-run 9-Dataset Benchmark";
    }
  });

  // Initial state load
  state.clinic = await apiJson("/api/state");
  renderAll();
});
