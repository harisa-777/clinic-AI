/* CarePulse Clinic Workspace & AI Evaluation Studio */

const state = {
  clinic: null,
  activeView: "dashboard",
  flowStep: "30m",
  globalQuery: "",
  attnQuery: "",
  labLoaded: false,
  userPickedDs: false,
};

const VIEW_TITLES = {
  dashboard: "Dashboard",
  patients: "Patients",
  appointments: "Appointments",
  doctors: "Doctors",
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
    let msg = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData && errData.error) msg = errData.error;
    } catch {
      const txt = await res.text();
      if (txt) msg = txt;
    }
    throw new Error(msg);
  }
  return res.json();
}

function matchesFilter(text, q) {
  return !q || text.toLowerCase().includes(q);
}

function renderFlowSvg(points) {
  const box = document.getElementById("flow-chart-box");
  if (!points || points.length === 0) {
    box.innerHTML = "";
    return;
  }

  const w = 640;
  const h = 210;
  const pad = { l: 32, r: 16, t: 18, b: 28 };
  const plotW = w - pad.l - pad.r;
  const plotH = h - pad.t - pad.b;
  const baseY = pad.t + plotH;

  const maxVal = Math.max(4, ...points.map((p) => p.count)) + 1;
  const coords = points.map((p, i) => ({
    x: pad.l + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW),
    y: pad.t + plotH - (p.count / maxVal) * plotH,
    label: p.label,
    count: p.count,
  }));

  let pathD = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i++) {
    const p0 = coords[Math.max(0, i - 1)];
    const p1 = coords[i];
    const p2 = coords[i + 1];
    const p3 = coords[Math.min(coords.length - 1, i + 2)];
    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = Math.min(baseY, Math.max(pad.t, p1.y + (p2.y - p0.y) / 6));
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = Math.min(baseY, Math.max(pad.t, p2.y - (p3.y - p1.y) / 6));
    pathD += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  }

  const areaD = `${pathD} L ${coords[coords.length - 1].x.toFixed(1)} ${baseY} L ${coords[0].x.toFixed(1)} ${baseY} Z`;
  const peak = coords.reduce((best, c) => (c.count > best.count ? c : best), coords[0]);

  let gridHtml = "";
  for (let s = 0; s <= 4; s++) {
    const val = Math.round((maxVal / 4) * s);
    const gy = pad.t + plotH - (s / 4) * plotH;
    gridHtml += `<line x1="${pad.l}" y1="${gy.toFixed(1)}" x2="${w - pad.r}" y2="${gy.toFixed(1)}" stroke="#f1f5f9" stroke-width="1"/>`;
    gridHtml += `<text x="${pad.l - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-size="10.5">${val}</text>`;
  }

  const stride = Math.max(1, Math.ceil(coords.length / 8));
  const xLabels = coords
    .filter((_, idx) => idx % stride === 0 || idx === coords.length - 1)
    .map((c) => `<text x="${c.x.toFixed(1)}" y="${h - 6}" text-anchor="middle" fill="#94a3b8" font-size="10.5">${esc(c.label)}</text>`)
    .join("");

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
      ${xLabels}
    </svg>`;
}

function renderTimeline(data) {
  const container = document.getElementById("timeline-container");
  const horizon = data.horizon_minutes || 480;
  const minTrackPx = Math.max(760, Math.round(horizon * 2.85));
  const ticks = [];
  for (let t = 0; t <= horizon; t += 30) {
    ticks.push(`<span>${minutesToHHMM(t)}</span>`);
  }

  const rowsHtml = data.doctors
    .map((doc) => {
      const shiftLeft = ((doc.shift_start / horizon) * 100).toFixed(2);
      const shiftWidth = (((doc.shift_end - doc.shift_start) / horizon) * 100).toFixed(2);
      const blocks = data.appointments
        .filter((a) => a.doctor_id === doc.id)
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

function renderNineDatasetsGrid(data) {
  const grid = document.getElementById("nine-datasets-grid");
  if (!grid || !data.datasets) return;
  const selKey = `${document.getElementById("clinic-portal-shift").value}_${document.getElementById("clinic-whole-day-size").value}`;

  grid.innerHTML = data.datasets
    .map((ds) => {
      const tag = ds.key === data.scenario_name ? "Active" : ds.size.toUpperCase();
      const title = `${ds.shift_label.split(" (")[0]} · ${ds.size.charAt(0).toUpperCase() + ds.size.slice(1)}`;
      return `
        <button type="button" class="ds-tile ${ds.key === selKey ? "is-selected" : ""}" data-ds-shift="${esc(ds.shift)}" data-ds-size="${esc(ds.size)}">
          <div class="ds-tile-top">
            <span>${esc(title)}</span>
            <span class="badge-neutral">${esc(tag)}</span>
          </div>
          <div class="ds-tile-sub">${ds.doctors_count} doctors · ${ds.requests_count} patient requests (<code>${esc(ds.key)}</code>)</div>
        </button>`;
    })
    .join("");
}

function renderAll() {
  const data = state.clinic;
  if (!data) return;

  const k = data.kpis;
  document.getElementById("kpi-scheduled").textContent = k.scheduled;
  document.getElementById("kpi-scheduled-sub").textContent = `Out of ${k.total_requests} requests today`;
  document.getElementById("kpi-open-slots").textContent = k.open_slots;
  document.getElementById("kpi-open-slots-sub").textContent = `Out of ${k.total_slots} total clinic slots`;
  document.getElementById("kpi-doctors").textContent = k.doctors_on_duty;
  document.getElementById("kpi-urgent").textContent = k.urgent_cases + k.waitlist_count;
  document.getElementById("kpi-urgent-sub").textContent = `${k.urgent_cases} urgent · ${k.waitlist_count} on waiting list`;
  document.getElementById("dash-wait-note").textContent = `Mean patient wait: ${k.avg_wait_min} min`;

  renderFlowSvg(data.flow[state.flowStep] || data.flow["30m"]);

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

  const combinedQ = (state.attnQuery || state.globalQuery).trim().toLowerCase();
  const attnRows = data.patients.filter(
    (p) => (p.is_waiting || p.priority <= 2) && matchesFilter(`${p.patient_name} ${p.id} ${p.location} ${p.alert}`, combinedQ)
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
            <td><button type="button" class="action-link" data-cancel-id="${esc(p.id)}">${p.is_waiting ? "Delete" : "Cancel"}</button></td>
          </tr>`
          )
          .join("");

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
            const cls = a.status === "Urgent Slot" ? "st-urgent" : a.status === "Confirmed" ? "st-confirmed" : "st-scheduled";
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

  const svcSel = document.getElementById("book-service");
  if (svcSel.options.length === 0 && data.services) {
    svcSel.innerHTML = data.services
      .map((s) => `<option value="${s.index}">${esc(s.name)} (${s.duration} min · ${esc(s.department)})</option>`)
      .join("");
  }

  document.getElementById("active-clinic-dataset-badge").textContent = `Active in Portal: ${data.scenario_name}`;
  if (!state.userPickedDs) {
    document.getElementById("clinic-portal-shift").value = data.active_shift;
    document.getElementById("clinic-whole-day-size").value = data.active_size;
  }
  renderNineDatasetsGrid(data);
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

async function loadLabBenchmarks() {
  try {
    const data = await apiJson("/api/lab/benchmarks");
    state.labLoaded = true;
    renderLabBenchmarks(data);
  } catch {
    showToast("Could not load benchmarks.");
  }
}

function renderLabBenchmarks(data) {
  document.getElementById("bench-solver-tbody").innerHTML = (data.solver_summary || [])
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

  document.getElementById("bench-repair-tbody").innerHTML = (data.repair_summary || [])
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

  document.getElementById("peas-dl").innerHTML = Object.entries(data.peas || {})
    .map(([k, v]) => `<div class="peas-item"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`)
    .join("");
}

function populateBookingTimes() {
  const opts = [];
  for (let m = 0; m <= 480; m += 15) {
    const val = minutesToHHMM(m);
    opts.push(`<option value="${val}">${val}</option>`);
  }
  const ear = document.getElementById("book-earliest");
  const lat = document.getElementById("book-latest");
  ear.innerHTML = opts.slice(0, -1).join("");
  lat.innerHTML = opts.slice(1).join("");
  ear.value = "09:30";
  lat.value = "12:00";
}

function setupDialogLightDismissFallback(dialog) {
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    dialog.addEventListener("click", (event) => {
      if (event.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      const inside = r.top <= event.clientY && event.clientY <= r.bottom && r.left <= event.clientX && event.clientX <= r.right;
      if (!inside) dialog.close();
    });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  populateBookingTimes();
  const bookDialog = document.getElementById("book-dialog");
  setupDialogLightDismissFallback(bookDialog);

  document.getElementById("clinic-date-label").textContent = new Date().toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.getElementById("topbar-lab-jump").addEventListener("click", () => switchView("lab"));
  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.jump));
  });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      state.flowStep = btn.dataset.flow;
      renderAll();
    });
  });

  document.getElementById("global-search").addEventListener("input", (e) => {
    state.globalQuery = e.target.value;
    renderAll();
  });
  document.getElementById("attn-search").addEventListener("input", (e) => {
    state.attnQuery = e.target.value;
    renderAll();
  });

  document.getElementById("reset-day-btn").addEventListener("click", async () => {
    const sh = (state.clinic && state.clinic.active_shift) || "full_day";
    const sz = (state.clinic && state.clinic.active_size) || "medium";
    state.clinic = await apiJson("/api/session", "POST", { shift: sh, size: sz, solver: "cpsat" });
    renderAll();
    showToast("Clinic schedule reset.");
  });

  document.getElementById("open-book-modal-btn").addEventListener("click", () => bookDialog.showModal());
  document.getElementById("book-cancel-btn").addEventListener("click", () => bookDialog.close("cancel"));
  bookDialog.addEventListener("close", () => {
    bookDialog.returnValue = "";
  });

  document.getElementById("book-patient-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiJson("/api/book", "POST", {
        patient_name: document.getElementById("book-name").value,
        service_index: Number(document.getElementById("book-service").value),
        priority: Number(document.getElementById("book-priority").value),
        earliest: document.getElementById("book-earliest").value,
        latest: document.getElementById("book-latest").value,
      });
      state.clinic = res;
      document.getElementById("book-name").value = "";
      bookDialog.close();
      renderAll();
      showToast(res.saved_message || "Patient added and saved.");
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById("main-content").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-cancel-id]");
    if (!btn) return;
    try {
      const res = await apiJson("/api/cancel", "POST", { request_id: btn.dataset.cancelId });
      state.clinic = res;
      renderAll();
      showToast(res.saved_message || "Patient removed and schedule saved.");
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById("doctor-leave-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiJson("/api/doctor-leave", "POST", {
        doctor_id: document.getElementById("leave-doctor-select").value,
        from_hhmm: document.getElementById("leave-time-select").value,
      });
      state.clinic = res;
      renderAll();
      showToast(res.saved_message || "Affected appointments reassigned and saved.");
    } catch (err) {
      showToast(err.message);
    }
  });

  async function triggerUndo() {
    const res = await apiJson("/api/undo", "POST");
    state.clinic = res;
    renderAll();
    showToast(res.undone ? "Restored previous schedule." : "Already at initial schedule.");
  }
  document.getElementById("topbar-undo-btn").addEventListener("click", triggerUndo);
  document.getElementById("sidebar-undo-btn").addEventListener("click", triggerUndo);

  document.getElementById("nine-datasets-grid").addEventListener("click", (e) => {
    const tile = e.target.closest("[data-ds-shift]");
    if (!tile) return;
    const sh = tile.dataset.dsShift;
    const sz = tile.dataset.dsSize;
    state.userPickedDs = true;
    for (const [sId, zId] of [
      ["clinic-portal-shift", "clinic-whole-day-size"],
      ["lab-shift", "lab-size"],
      ["lab-repair-shift", "lab-repair-size"],
    ]) {
      document.getElementById(sId).value = sh;
      document.getElementById(zId).value = sz;
    }
    renderNineDatasetsGrid(state.clinic);
  });

  for (const id of ["clinic-portal-shift", "clinic-whole-day-size"]) {
    document.getElementById(id).addEventListener("change", () => {
      state.userPickedDs = true;
      renderNineDatasetsGrid(state.clinic);
    });
  }

  document.getElementById("lab-clinic-size-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sh = document.getElementById("clinic-portal-shift").value;
    const sz = document.getElementById("clinic-whole-day-size").value;
    const solver = document.getElementById("clinic-whole-day-solver").value;
    state.userPickedDs = false;
    state.clinic = await apiJson("/api/session", "POST", { shift: sh, size: sz, solver });
    renderAll();
    showToast(`Loaded ${sh}_${sz} (${solver}) into Clinic Portal.`);
  });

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
        img.src = `${img.src.split("?")[0]}?t=${Date.now()}`;
      });
      showToast("9-dataset benchmarks refreshed.");
    } finally {
      btn.disabled = false;
      btn.textContent = "Re-run 9-Dataset Benchmark";
    }
  });

  state.clinic = await apiJson("/api/state");
  renderAll();
});
