/* SolveX — Full-Stack Client Controller (Customer Portal + Admin Console) */

const CHART_INSTANCES = {};

const APP_STATE = {
  user: null,
  lastFiledTicketId: null,
  inlineRatingValue: 0,
  modalRatingTicketId: null,
  modalRatingValue: 0,
  cancelContext: null, // { mode: "customer" | "admin", ticketId: string }
  adminPage: 1,
  adminTotalPages: 1,
  activeDrawerTicket: null,
};

const PALETTE = {
  bg: "#F9F7F7",
  tint: "#DBE2EF",
  primary: "#3F72AF",
  navy: "#112D4E",
  high: "#C62828",
  medium: "#B26A00",
  low: "#2E7D32",
  gold: "#F5B301",
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg) {
  const box = document.getElementById("toastBox");
  const msgEl = document.getElementById("toastMsg");
  const bar = document.getElementById("toastProgress");
  if (!box || !msgEl) return;

  msgEl.textContent = msg;
  box.classList.remove("show");
  if (bar) {
    bar.style.animation = "none";
    void bar.offsetWidth;
    bar.style.animation = "";
  }
  box.classList.add("show");

  clearTimeout(box._timer);
  box._timer = setTimeout(() => {
    box.classList.remove("show");
  }, 3600);
}

async function safeJsonFetch(url, options = {}) {
  try {
    const res = await fetch(url, { credentials: "same-origin", ...options });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 && APP_STATE.user && !url.includes("/login")) {
        APP_STATE.user = null;
        setAuthenticatedUI(null);
        showToast("Your session expired. Please sign in again.");
      }
      return { ok: false, status: res.status, error: data.error || `Request failed (${res.status})` };
    }
    return { ok: true, status: res.status, data };
  } catch (err) {
    return { ok: false, status: 0, error: "Network error while contacting SolveX." };
  }
}

function setButtonLoading(btn, loading) {
  if (!btn) return;
  btn.classList.toggle("is-loading", loading);
  btn.disabled = loading;
}

function priorityBadgeClass(priority) {
  const p = String(priority || "").toLowerCase();
  if (p === "high") return "badge-high";
  if (p === "medium") return "badge-medium";
  return "badge-low";
}

function statusBadgeClass(status) {
  const map = {
    Open: "status-open",
    "In Progress": "status-progress",
    Escalated: "status-escalated",
    Resolved: "status-resolved",
    Cancelled: "status-cancelled",
  };
  return map[status] || "status-open";
}

function sentimentClass(sentiment) {
  const s = String(sentiment || "Neutral").toLowerCase();
  if (s === "negative") return "tone-negative";
  if (s === "positive") return "tone-positive";
  return "";
}

function renderStarsInline(rating) {
  if (rating == null || Number.isNaN(Number(rating))) {
    return `<span class="muted">Not rated</span>`;
  }
  const count = Math.max(0, Math.min(5, Math.round(Number(rating))));
  let out = `<span class="stars-display" aria-label="${count} out of 5 stars">`;
  for (let i = 1; i <= 5; i += 1) {
    out += `<span class="star-char ${i <= count ? "filled" : ""}" aria-hidden="true">&#9733;</span>`;
  }
  out += `</span>`;
  return out;
}

/* ==================== AUTH & ROLE ROUTING ==================== */
function setAuthenticatedUI(user) {
  APP_STATE.user = user || null;

  const authSection = document.getElementById("authSection");
  const mainNav = document.getElementById("mainNav");
  const adminNav = document.getElementById("adminNav");
  const userBar = document.getElementById("userBar");
  const emailsBtn = document.getElementById("openEmailsBtn");

  document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));

  if (!user) {
    authSection.style.display = "grid";
    mainNav.style.display = "none";
    adminNav.style.display = "none";
    userBar.style.display = "none";
    if (window.Motion) window.Motion.closeDrawer("ticketDrawerBackdrop");
    return;
  }

  authSection.style.display = "none";
  userBar.style.display = "flex";
  document.getElementById("userGreeting").textContent =
    user.role === "admin" ? `${user.name} (Admin)` : `${user.name}`;

  if (user.role === "admin") {
    mainNav.style.display = "none";
    adminNav.style.display = "flex";
    if (emailsBtn) emailsBtn.style.display = "none";
    switchPage("adminDashboardPage");
  } else {
    adminNav.style.display = "none";
    mainNav.style.display = "flex";
    if (emailsBtn) emailsBtn.style.display = "inline-flex";
    switchPage("overviewPage");
    loadTickets();
    loadAnalytics();
  }
}

function switchPage(pageId) {
  const isAdmin = APP_STATE.user && APP_STATE.user.role === "admin";
  const navId = isAdmin ? "adminNav" : "mainNav";
  const indicatorId = isAdmin ? "adminNavIndicator" : "navIndicator";

  const applySwitch = () => {
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
    const target = document.getElementById(pageId);
    if (target) {
      target.classList.add("active");
      if (window.Motion) {
        window.Motion.initScrollReveals(target);
        window.Motion.initSpotlights(target);
      }
    }

    let activeBtn = null;
    document.querySelectorAll(`#${navId} .nav-btn`).forEach((btn) => {
      const isMatch = btn.dataset.page === pageId;
      btn.classList.toggle("active", isMatch);
      if (isMatch) activeBtn = btn;
    });

    if (activeBtn && window.Motion) {
      requestAnimationFrame(() => window.Motion.moveNavIndicator(activeBtn, navId, indicatorId));
    }

    if (pageId === "observatoryPage" || pageId === "aboutPage") loadAnalytics();
    if (pageId === "triagePage") loadTickets();
    if (pageId === "adminDashboardPage") loadAdminDashboard();
    if (pageId === "adminTicketsPage") loadAdminTickets();
    if (pageId === "adminRatingsPage") loadAdminRatings();
    if (pageId === "adminActivityPage") loadAdminActivity();
  };

  if (
    typeof document.startViewTransition === "function" &&
    (!window.Motion || !window.Motion.prefersReducedMotion())
  ) {
    document.startViewTransition(applySwitch);
  } else {
    applySwitch();
  }
}

/* ==================== STAR RADIO WIDGET ==================== */
function setupStarGroup(groupId, onSelect) {
  const group = document.getElementById(groupId);
  if (!group) return null;
  const buttons = Array.from(group.querySelectorAll(".star-btn"));
  let current = 0;

  const paint = (count) => {
    buttons.forEach((btn, idx) => {
      const active = idx < count;
      btn.classList.toggle("is-lit", active);
    });
  };

  const setValue = (val, animate = false) => {
    current = val;
    buttons.forEach((btn, idx) => {
      const checked = idx + 1 === val;
      btn.setAttribute("aria-checked", checked ? "true" : "false");
      btn.tabIndex = checked || (val === 0 && idx === 0) ? 0 : -1;
    });
    paint(val);
    if (animate && window.Motion) window.Motion.triggerStarPop(group, val);
    onSelect(val);
  };

  buttons.forEach((btn, idx) => {
    const starVal = idx + 1;

    btn.addEventListener("mouseenter", () => paint(starVal));
    btn.addEventListener("focus", () => paint(current || starVal));
    btn.addEventListener("click", () => setValue(starVal, true));

    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowUp") {
        e.preventDefault();
        const next = Math.min(5, (current || starVal) + 1);
        setValue(next, true);
        buttons[next - 1].focus();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
        e.preventDefault();
        const prev = Math.max(1, (current || starVal) - 1);
        setValue(prev, true);
        buttons[prev - 1].focus();
      } else if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        setValue(starVal, true);
      }
    });
  });

  group.addEventListener("mouseleave", () => paint(current));

  return {
    reset() {
      setValue(0, false);
    },
    getValue() {
      return current;
    },
  };
}

let inlineStarControl = null;
let modalStarControl = null;

/* ==================== CUSTOMER FILE COMPLAINT & RATING ==================== */
function renderPrediction(data) {
  if (!data || !data.priority) return;

  document.getElementById("resultPlaceholder").style.display = "none";
  document.getElementById("triageLoader").style.display = "none";
  document.getElementById("resultContent").style.display = "block";

  const pBadge = document.getElementById("resPriorityBadge");
  const pLower = String(data.priority).toLowerCase();
  pBadge.textContent = data.priority;
  pBadge.className = `badge ${priorityBadgeClass(data.priority)} badge-pop`;

  const sBadge = document.getElementById("resSentimentBadge");
  const sentiment = data.sentiment || "Neutral";
  sBadge.textContent = `${sentiment} Tone`;
  sBadge.className = `badge badge-tone ${sentimentClass(sentiment)} badge-pop`;

  document.getElementById("resResponseTime").textContent = data.expected_response || "12-24 hours";

  const confPct = (data.confidence || 0) * 100;
  const confEl = document.getElementById("resConfidence");
  if (window.Motion) {
    window.Motion.animateCount(confEl, confPct, { decimals: 1, suffix: "%", duration: 600 });
    const arc = document.getElementById("confidenceArc");
    if (arc) {
      arc.style.stroke =
        pLower === "high" ? PALETTE.high : pLower === "medium" ? PALETTE.medium : PALETTE.low;
      window.Motion.setRingPercent(arc, 314.16, confPct);
    }
  } else {
    confEl.textContent = `${confPct.toFixed(1)}%`;
  }

  const reviewEl = document.getElementById("reviewNotice");
  reviewEl.style.display = data.needs_review ? "block" : "none";

  const filedBanner = document.getElementById("ticketFiledBanner");
  const ticketIdEl = document.getElementById("resTicketId");
  const ratingCard = document.getElementById("ratingCard");

  if (data.ticket && data.ticket.ticket_id) {
    filedBanner.style.display = "flex";
    if (window.Motion) {
      window.Motion.animateCheckmark(filedBanner);
      window.Motion.typeMonoText(ticketIdEl, data.ticket.ticket_id);
    } else {
      ticketIdEl.textContent = data.ticket.ticket_id;
    }

    // Show 5-star experience rating card
    APP_STATE.lastFiledTicketId = data.ticket.ticket_id;
    APP_STATE.inlineRatingValue = 0;
    if (inlineStarControl) inlineStarControl.reset();
    const commentEl = document.getElementById("ratingComment");
    if (commentEl) commentEl.value = "";
    updateCharCounter("ratingComment", "ratingCommentCount", 300);

    document.getElementById("ratingTicketLabel").textContent = data.ticket.ticket_id;
    document.getElementById("ratingFormWrap").style.display = "block";
    document.getElementById("ratingThankYou").style.display = "none";
    ratingCard.style.display = "block";
  } else {
    filedBanner.style.display = "none";
    ratingCard.style.display = "none";
  }

  const probs = data.probabilities || {};
  const highPct = (probs.High || 0) * 100;
  const medPct = (probs.Medium || 0) * 100;
  const lowPct = (probs.Low || 0) * 100;

  document.getElementById("pctHigh").textContent = `${highPct.toFixed(1)}%`;
  document.getElementById("pctMed").textContent = `${medPct.toFixed(1)}%`;
  document.getElementById("pctLow").textContent = `${lowPct.toFixed(1)}%`;

  requestAnimationFrame(() => {
    if (window.Motion) {
      window.Motion.setBarPercent(document.getElementById("barHigh"), highPct);
      window.Motion.setBarPercent(document.getElementById("barMed"), medPct);
      window.Motion.setBarPercent(document.getElementById("barLow"), lowPct);
    }
  });
}

async function runSteppedLoader() {
  const placeholder = document.getElementById("resultPlaceholder");
  const content = document.getElementById("resultContent");
  const loader = document.getElementById("triageLoader");
  const steps = loader.querySelectorAll(".loader-step");

  placeholder.style.display = "none";
  content.style.display = "none";
  loader.style.display = "block";
  steps.forEach((s) => s.classList.remove("active", "done"));

  if (window.Motion && window.Motion.prefersReducedMotion()) {
    steps.forEach((s) => s.classList.add("active"));
    return;
  }

  for (let i = 0; i < steps.length; i += 1) {
    steps[i].classList.add("active");
    await new Promise((r) => setTimeout(r, 130));
    steps[i].classList.remove("active");
    steps[i].classList.add("done");
  }
}

async function submitTriage(fileTicket) {
  const text = document.getElementById("complaintText").value;
  const complaint_type = document.getElementById("complaintType").value;
  const customer_tier = document.getElementById("customerTier").value;
  const product_review = document.getElementById("productReview").value;
  const submitBtn = document.getElementById("submitTriageBtn");

  if (fileTicket) setButtonLoading(submitBtn, true);

  const [res] = await Promise.all([
    safeJsonFetch("/api/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        complaint_type,
        customer_tier,
        product_review,
        file_ticket: fileTicket,
      }),
    }),
    runSteppedLoader(),
  ]);

  if (fileTicket) setButtonLoading(submitBtn, false);

  if (!res.ok) {
    document.getElementById("triageLoader").style.display = "none";
    document.getElementById("resultPlaceholder").style.display = "flex";
    return showToast(res.error);
  }

  renderPrediction(res.data);
  if (fileTicket) {
    await loadTickets();
    showToast("Complaint filed and receipt saved to your mailbox.");
  } else {
    showToast("Preview generated.");
  }
}

async function submitTicketRating(ticketId, ratingVal, comment, onSuccess) {
  if (!ticketId) return;
  if (!ratingVal || ratingVal < 1 || ratingVal > 5) {
    showToast("Please select a star rating from 1 to 5.");
    return;
  }
  const res = await safeJsonFetch(`/api/tickets/${encodeURIComponent(ticketId)}/rating`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rating: ratingVal, comment }),
  });
  if (!res.ok) {
    showToast(res.error);
    return;
  }
  showToast("Thank you for rating your SolveX experience!");
  await loadTickets();
  if (onSuccess) onSuccess(res.data.ticket);
}

/* ==================== CUSTOMER TICKETS & EMAILS ==================== */
async function loadTickets() {
  const res = await safeJsonFetch("/api/tickets");
  if (!res.ok) return;
  const tbody = document.getElementById("ticketsTbody");
  const tickets = res.data.tickets || [];

  if (!tickets.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No complaints filed yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = tickets
    .map((t, idx) => {
      const pCls = priorityBadgeClass(t.priority);
      const stCls = statusBadgeClass(t.status);
      const sCls = sentimentClass(t.sentiment);
      const msgHtml = t.customer_message
        ? `<div class="ticket-team-msg"><strong>Team message:</strong> ${escapeHtml(t.customer_message)}</div>`
        : "";
      const cancelHtml = t.cancel_reason
        ? `<div class="ticket-team-msg"><strong>Cancelled:</strong> ${escapeHtml(t.cancel_reason)}</div>`
        : "";
      const ratingCell =
        t.service_rating != null
          ? renderStarsInline(t.service_rating)
          : `<button class="btn btn-secondary btn-xs rate-later-btn" type="button" data-ticket="${escapeHtml(t.ticket_id)}">Rate this service</button>`;
      const actionCell =
        t.status === "Open"
          ? `<button class="btn btn-danger-outline btn-xs cust-cancel-btn" type="button" data-ticket="${escapeHtml(t.ticket_id)}">Cancel</button>`
          : `<span class="muted">—</span>`;

      return `
        <tr class="ticket-row-anim" style="--i:${Math.min(idx, 10)};">
          <td data-label="Ticket" class="mono"><strong>${escapeHtml(t.ticket_id)}</strong></td>
          <td data-label="Status"><span class="badge status-badge ${stCls}">${escapeHtml(t.status_label || t.status)}</span></td>
          <td data-label="Priority">
            <span class="badge ${pCls}">${escapeHtml(t.priority)}</span>
            <div class="sub-meta mono">${escapeHtml(t.expected_response)}</div>
          </td>
          <td data-label="Tone"><span class="badge badge-tone ${sCls}">${escapeHtml(t.sentiment || "Neutral")}</span></td>
          <td data-label="Details">
            <div class="ticket-cat">${escapeHtml(t.complaint_type)}</div>
            <div>${escapeHtml(t.complaint_text)}</div>
            ${msgHtml}${cancelHtml}
          </td>
          <td data-label="Rating">${ratingCell}</td>
          <td data-label="Action">${actionCell}</td>
        </tr>
      `;
    })
    .join("");
}

function openEmailsModal(emails) {
  const modal = document.getElementById("emailsModal");
  const container = document.getElementById("emailsList");
  if (!emails || !emails.length) {
    container.innerHTML = `<p class="muted">No email receipts recorded yet.</p>`;
  } else {
    container.innerHTML = emails
      .map(
        (em) => `
          <div class="email-item">
            <div><strong>Subject:</strong> ${escapeHtml(em.subject)}</div>
            <div class="muted" style="font-size:0.82rem;margin-top:2px;">
              From: <span class="mono">${escapeHtml(em.sender || "noreply@solvex.local")}</span>
              · To: ${escapeHtml(em.recipient)}
              · <span class="mono">${escapeHtml(em.created_at)}</span>
            </div>
            <iframe class="receipt-frame" sandbox="" srcdoc="${escapeHtml(em.html_body)}"></iframe>
          </div>
        `
      )
      .join("");
  }
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  const closeBtn = document.getElementById("closeEmailsBtn");
  if (closeBtn) closeBtn.focus();
}

function closeModal(modalId) {
  const modal = document.getElementById(modalId);
  if (!modal) return;
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
}

function openRateLaterModal(ticketId) {
  APP_STATE.modalRatingTicketId = ticketId;
  APP_STATE.modalRatingValue = 0;
  if (modalStarControl) modalStarControl.reset();
  const commentEl = document.getElementById("modalRatingComment");
  if (commentEl) commentEl.value = "";
  updateCharCounter("modalRatingComment", "modalRatingCommentCount", 300);

  document.getElementById("rateModalTitle").textContent = `Rate service for ${ticketId}`;
  const modal = document.getElementById("rateModal");
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  const firstStar = modal.querySelector(".star-btn");
  if (firstStar) firstStar.focus();
}

function openCancelModal(mode, ticketId) {
  APP_STATE.cancelContext = { mode, ticketId };
  document.getElementById("cancelModalTitle").textContent = `Cancel ticket ${ticketId}`;
  document.getElementById("cancelModalDesc").textContent =
    mode === "admin"
      ? "Cancelling a ticket is final and sends a status update to the customer. Please provide a reason (3–300 characters)."
      : "Are you sure you want to cancel this complaint? Please tell us why (3–300 characters).";

  const reasonEl = document.getElementById("cancelReasonInput");
  reasonEl.value = "";
  updateCharCounter("cancelReasonInput", "cancelReasonCount", 300);

  const modal = document.getElementById("cancelModal");
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  reasonEl.focus();
}

/* ==================== CHARTS (CHART.JS + OFFLINE CANVAS FALLBACK) ==================== */
function destroyChart(key) {
  if (CHART_INSTANCES[key]) {
    CHART_INSTANCES[key].destroy();
    delete CHART_INSTANCES[key];
  }
}

function drawFallbackBar(canvas, labels, values, colors) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = (canvas.width = canvas.parentElement.clientWidth || 420);
  const h = (canvas.height = 240);
  ctx.clearRect(0, 0, w, h);

  const maxVal = Math.max(...values, 1);
  const padX = 32;
  const slot = (w - padX * 2) / Math.max(labels.length, 1);
  const barW = Math.min(54, Math.max(12, slot - 12));

  labels.forEach((lbl, i) => {
    const x = padX + i * slot + (slot - barW) / 2;
    const barH = ((h - 70) * (values[i] || 0)) / maxVal;
    const y = h - 34 - barH;

    ctx.fillStyle = Array.isArray(colors) ? colors[i % colors.length] : colors;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, barW, barH, [6, 6, 0, 0]);
    else ctx.rect(x, y, barW, barH);
    ctx.fill();

    ctx.fillStyle = PALETTE.navy;
    ctx.font = "600 11px monospace";
    ctx.textAlign = "center";
    if (values[i] > 0 || labels.length <= 7) {
      ctx.fillText(String(values[i]), x + barW / 2, Math.max(14, y - 6));
    }

    ctx.fillStyle = PALETTE.navy;
    ctx.font = "600 11px sans-serif";
    const shortLbl = String(lbl).length > 10 ? String(lbl).slice(0, 9) + "…" : String(lbl);
    ctx.fillText(shortLbl, x + barW / 2, h - 12);
  });
}

function drawFallbackDoughnut(canvas, labels, values, colors) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = (canvas.width = canvas.parentElement.clientWidth || 420);
  const h = (canvas.height = 240);
  ctx.clearRect(0, 0, w, h);

  const total = values.reduce((a, b) => a + b, 0) || 1;
  const cx = w * 0.3;
  const cy = h / 2;
  const r = Math.min(cx - 14, cy - 14);
  let angle = -Math.PI / 2;

  values.forEach((v, i) => {
    const slice = (v / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, angle, angle + slice);
    ctx.closePath();
    ctx.fillStyle = colors[i % colors.length];
    ctx.fill();
    angle += slice;
  });

  ctx.beginPath();
  ctx.arc(cx, cy, r * 0.56, 0, Math.PI * 2);
  ctx.fillStyle = "#FFFFFF";
  ctx.fill();

  labels.forEach((lbl, i) => {
    const lx = w * 0.58;
    const ly = 36 + i * 32;
    ctx.fillStyle = colors[i % colors.length];
    ctx.fillRect(lx, ly - 10, 12, 12);
    ctx.fillStyle = PALETTE.navy;
    ctx.font = "600 12px sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(`${lbl} (${values[i]})`, lx + 18, ly);
  });
}

function renderBarChart(key, canvasId, labels, values, colors) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;

  if (typeof Chart === "undefined") {
    drawFallbackBar(canvas, labels, values, colors);
    return;
  }

  destroyChart(key);
  const reduced = window.Motion && window.Motion.prefersReducedMotion();

  CHART_INSTANCES[key] = new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Count",
          data: values,
          backgroundColor: colors,
          borderRadius: 8,
          borderSkipped: false,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: reduced
        ? false
        : { duration: 650, easing: "easeOutQuart", delay: (ctx) => ctx.dataIndex * 65 },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: PALETTE.navy,
          titleColor: "#FFFFFF",
          bodyColor: PALETTE.bg,
          padding: 10,
          cornerRadius: 8,
        },
      },
      scales: {
        x: { ticks: { color: PALETTE.navy, font: { weight: "600" } }, grid: { display: false } },
        y: {
          beginAtZero: true,
          ticks: { color: PALETTE.navy, precision: 0 },
          grid: { color: "rgba(17, 45, 78, 0.08)" },
        },
      },
    },
  });
}

function renderDoughnutChart(key, canvasId, labels, values, colors) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;

  if (typeof Chart === "undefined") {
    drawFallbackDoughnut(canvas, labels, values, colors);
    return;
  }

  destroyChart(key);
  const reduced = window.Motion && window.Motion.prefersReducedMotion();

  CHART_INSTANCES[key] = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: values,
          backgroundColor: colors,
          borderColor: "#FFFFFF",
          borderWidth: 2,
          hoverOffset: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "60%",
      animation: reduced ? false : { duration: 750, easing: "easeOutQuart" },
      plugins: {
        legend: {
          position: "bottom",
          labels: { color: PALETTE.navy, padding: 12, boxWidth: 12, usePointStyle: true },
        },
        tooltip: {
          backgroundColor: PALETTE.navy,
          titleColor: "#FFFFFF",
          bodyColor: PALETTE.bg,
          padding: 10,
          cornerRadius: 8,
        },
      },
    },
  });
}

/* ==================== CUSTOMER ANALYTICS (OBSERVATORY + OVERVIEW) ==================== */
async function loadAnalytics() {
  const res = await safeJsonFetch("/api/analytics");
  if (!res.ok) return;
  const { total_rows, priority_counts, type_counts, metrics } = res.data;

  if (typeof total_rows === "number") {
    const rowsEl = document.getElementById("statRows");
    if (window.Motion) window.Motion.animateCount(rowsEl, total_rows, { duration: 600 });
    else if (rowsEl) rowsEl.textContent = total_rows.toLocaleString();
  }

  if (metrics && typeof metrics.holdout_accuracy === "number") {
    const accPct = metrics.holdout_accuracy * 100;
    const f1Pct = (metrics.weighted_f1 || 0) * 100;
    const highRecPct = (metrics.high_priority_recall || 0) * 100;

    if (window.Motion) {
      window.Motion.animateCount(document.getElementById("statAcc"), accPct, { decimals: 1, suffix: "%" });
      window.Motion.animateCount(document.getElementById("statF1"), f1Pct, { decimals: 1, suffix: "%" });
      window.Motion.animateCount(document.getElementById("statHighRec"), highRecPct, { decimals: 1, suffix: "%" });
      window.Motion.setRingPercent(document.getElementById("accRingProgress"), 163.36, accPct);

      if (typeof metrics.group_cv_dt_mean === "number") {
        window.Motion.animateCount(document.getElementById("aboutCvDt"), metrics.group_cv_dt_mean * 100, { decimals: 1, suffix: "%" });
      }
      if (typeof metrics.group_cv_lr_mean === "number") {
        window.Motion.animateCount(document.getElementById("aboutCvLr"), metrics.group_cv_lr_mean * 100, { decimals: 1, suffix: "%" });
      }
      if (typeof metrics.group_cv_rf_mean === "number") {
        window.Motion.animateCount(document.getElementById("aboutCvRf"), metrics.group_cv_rf_mean * 100, { decimals: 1, suffix: "%" });
      }
      if (typeof metrics.deduplicated_rows === "number") {
        window.Motion.animateCount(document.getElementById("aboutDedup"), metrics.deduplicated_rows, { duration: 600 });
      }
    }
  }

  renderBarChart(
    "custPriority",
    "priorityChart",
    ["High", "Medium", "Low"],
    [priority_counts?.High || 0, priority_counts?.Medium || 0, priority_counts?.Low || 0],
    [PALETTE.high, PALETTE.medium, PALETTE.low]
  );

  const catLabels = Object.keys(type_counts || {});
  const catVals = catLabels.map((k) => type_counts[k]);
  renderDoughnutChart("custCategory", "categoryChart", catLabels, catVals, [
    PALETTE.navy,
    PALETTE.primary,
    "#648EC2",
    "#96B4D9",
    PALETTE.tint,
  ]);
}

/* ==================== ADMIN CONSOLE ==================== */
async function loadAdminDashboard() {
  const res = await safeJsonFetch("/api/admin/dashboard");
  if (!res.ok) return;

  const { kpis, charts } = res.data;
  const setCount = (id, val) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (window.Motion) window.Motion.animateCount(el, Number(val) || 0, { duration: 550 });
    else el.textContent = String(val ?? 0);
  };

  setCount("kpiTotal", kpis.total);
  setCount("kpiOpen", kpis.open);
  setCount("kpiHighOpen", kpis.high_priority_open);
  setCount("kpiEscalated", kpis.escalated);
  setCount("kpiResolved", kpis.resolved);

  const avgEl = document.getElementById("kpiAvgRating");
  const starsEl = document.getElementById("kpiAvgStars");
  const cntEl = document.getElementById("kpiRatingCount");
  if (kpis.avg_rating != null) {
    avgEl.textContent = `${kpis.avg_rating.toFixed(2)} / 5`;
    starsEl.innerHTML = renderStarsInline(kpis.avg_rating);
    cntEl.textContent = `${kpis.rating_count} rating${kpis.rating_count === 1 ? "" : "s"}`;
  } else {
    avgEl.textContent = "No ratings";
    starsEl.innerHTML = renderStarsInline(0);
    cntEl.textContent = "0 ratings";
  }

  const stLabels = ["Open", "In Progress", "Escalated", "Resolved", "Cancelled"];
  const stVals = stLabels.map((s) => charts.by_status?.[s] || 0);
  renderBarChart("adminStatus", "adminStatusChart", stLabels, stVals, [
    PALETTE.primary,
    "#2B5994",
    PALETTE.medium,
    PALETTE.low,
    "#64748B",
  ]);

  const prLabels = ["High", "Medium", "Low"];
  const prVals = prLabels.map((p) => charts.by_priority?.[p] || 0);
  renderDoughnutChart("adminPriority", "adminPriorityChart", prLabels, prVals, [
    PALETTE.high,
    PALETTE.medium,
    PALETTE.low,
  ]);

  const rLabels = ["1 ★", "2 ★", "3 ★", "4 ★", "5 ★"];
  const rVals = ["1", "2", "3", "4", "5"].map((k) => charts.rating_distribution?.[k] || 0);
  renderBarChart("adminRatings", "adminRatingChart", rLabels, rVals, PALETTE.gold);

  const daily = charts.daily_14d || [];
  renderBarChart(
    "adminDaily",
    "adminDailyChart",
    daily.map((d) => d.date.slice(5)),
    daily.map((d) => d.count),
    PALETTE.primary
  );
}

function buildAdminFilterParams(includePagination = true) {
  const params = new URLSearchParams();
  const q = document.getElementById("adminSearchInput")?.value.trim() || "";
  const status = document.getElementById("adminFilterStatus")?.value || "";
  const priority = document.getElementById("adminFilterPriority")?.value || "";
  const category = document.getElementById("adminFilterCategory")?.value || "";
  const rating = document.getElementById("adminFilterRating")?.value || "";
  const sort = document.getElementById("adminSortSelect")?.value || "newest";

  if (q) params.set("q", q);
  if (status) params.set("status", status);
  if (priority) params.set("priority", priority);
  if (category) params.set("category", category);
  if (rating) params.set("rating", rating);
  if (sort) params.set("sort", sort);

  if (includePagination) {
    params.set("page", String(APP_STATE.adminPage));
    params.set("per_page", "10");
  }
  return params;
}

async function loadAdminTickets() {
  const params = buildAdminFilterParams(true);
  const res = await safeJsonFetch(`/api/admin/tickets?${params.toString()}`);
  if (!res.ok) return;

  const { tickets, total, page, total_pages } = res.data;
  APP_STATE.adminPage = page;
  APP_STATE.adminTotalPages = total_pages;

  document.getElementById("adminTicketsCount").textContent = `${total} ticket${total === 1 ? "" : "s"}`;
  document.getElementById("adminPageInfo").textContent = `Page ${page} of ${total_pages}`;
  document.getElementById("adminPrevPageBtn").disabled = page <= 1;
  document.getElementById("adminNextPageBtn").disabled = page >= total_pages;

  const tbody = document.getElementById("adminTicketsTbody");
  if (!tickets.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No tickets match the current filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = tickets
    .map(
      (t, idx) => `
        <tr class="clickable-row ticket-row-anim" tabindex="0" role="button" data-ticket-id="${escapeHtml(t.ticket_id)}" style="--i:${Math.min(idx, 10)};">
          <td data-label="Ticket" class="mono"><strong>${escapeHtml(t.ticket_id)}</strong></td>
          <td data-label="Customer">
            <div><strong>${escapeHtml(t.customer_name)}</strong></div>
            <div class="sub-meta">${escapeHtml(t.customer_email)}</div>
          </td>
          <td data-label="Status"><span class="badge status-badge ${statusBadgeClass(t.status)}">${escapeHtml(t.status)}</span></td>
          <td data-label="Priority">
            <span class="badge ${priorityBadgeClass(t.priority)}">${escapeHtml(t.priority)}</span>
            <div class="sub-meta mono">${escapeHtml(t.expected_response)}</div>
          </td>
          <td data-label="Category">${escapeHtml(t.complaint_type)}</td>
          <td data-label="Rating">${renderStarsInline(t.service_rating)}</td>
          <td data-label="Created" class="mono sub-meta">${escapeHtml(t.created_at)}</td>
        </tr>
      `
    )
    .join("");
}

function populateAdminDrawer(ticket, events) {
  APP_STATE.activeDrawerTicket = ticket;

  document.getElementById("drawerTicketId").textContent = ticket.ticket_id;

  const stBadge = document.getElementById("drawerStatusBadge");
  stBadge.textContent = ticket.status;
  stBadge.className = `badge status-badge ${statusBadgeClass(ticket.status)}`;
  if (window.Motion) window.Motion.pulseStatusBadge(stBadge);

  const prBadge = document.getElementById("drawerPriorityBadge");
  prBadge.textContent = ticket.priority;
  prBadge.className = `badge ${priorityBadgeClass(ticket.priority)}`;

  document.getElementById("drawerConfidence").textContent = `${((ticket.confidence || 0) * 100).toFixed(1)}%`;
  document.getElementById("drawerResponseTime").textContent = ticket.expected_response || "—";
  document.getElementById("drawerCreatedAt").textContent = ticket.created_at || "—";
  document.getElementById("drawerCustomerInfo").textContent = `${ticket.customer_name} (${ticket.customer_email})`;
  document.getElementById("drawerCategoryTier").textContent = `${ticket.complaint_type} · ${ticket.customer_tier} Tier · ${ticket.sentiment} Tone`;
  document.getElementById("drawerComplaintText").textContent = ticket.complaint_text;
  document.getElementById("drawerProductReview").textContent = ticket.product_review || "No product review provided.";

  const ratingBlock = document.getElementById("drawerRatingBlock");
  if (ticket.service_rating != null) {
    ratingBlock.innerHTML = `${renderStarsInline(ticket.service_rating)} <span class="mono" style="margin-left:6px;">${ticket.service_rating}/5</span>${
      ticket.rating_comment ? `<p class="drawer-note-text">${escapeHtml(ticket.rating_comment)}</p>` : ""
    }`;
  } else {
    ratingBlock.innerHTML = `<span class="muted">Not rated yet.</span>`;
  }

  document.getElementById("drawerAdminNote").value = ticket.admin_note || "";
  document.getElementById("drawerCustomerMsg").value = "";

  // Toggle allowed action buttons based on current status
  const isFinal = ticket.status === "Resolved" || ticket.status === "Cancelled";
  document.getElementById("drawerActionAccept").disabled = ticket.status !== "Open";
  document.getElementById("drawerActionEscalate").disabled = !(ticket.status === "Open" || ticket.status === "In Progress");
  document.getElementById("drawerActionResolve").disabled = isFinal;
  document.getElementById("drawerActionCancel").disabled = isFinal;

  // Timeline
  const timeline = document.getElementById("drawerTimeline");
  if (!events || !events.length) {
    timeline.innerHTML = `<p class="muted">No status events recorded yet.</p>`;
  } else {
    timeline.innerHTML = events
      .map(
        (ev) => `
          <div class="drawer-event">
            <div class="drawer-event-head">
              <strong>${escapeHtml(ev.action)}</strong>
              <span class="mono sub-meta">${escapeHtml(ev.timestamp)}</span>
            </div>
            <div class="sub-meta">${escapeHtml(ev.from_status)} &rarr; <strong>${escapeHtml(ev.to_status)}</strong> · by ${escapeHtml(ev.actor)}</div>
            ${ev.note ? `<div class="drawer-event-note">${escapeHtml(ev.note)}</div>` : ""}
          </div>
        `
      )
      .join("");
  }
}

async function openAdminTicketDrawer(ticketId) {
  const res = await safeJsonFetch(`/api/admin/tickets/${encodeURIComponent(ticketId)}`);
  if (!res.ok) return showToast(res.error);
  populateAdminDrawer(res.data.ticket, res.data.events);
  if (window.Motion) window.Motion.openDrawer("ticketDrawerBackdrop", "closeDrawerBtn");
}

async function runAdminTicketAction(action, reason = "") {
  const ticket = APP_STATE.activeDrawerTicket;
  if (!ticket) return;

  const admin_note = document.getElementById("drawerAdminNote").value;
  const customer_message = document.getElementById("drawerCustomerMsg").value;

  const res = await safeJsonFetch(`/api/admin/tickets/${encodeURIComponent(ticket.ticket_id)}/action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, admin_note, customer_message, reason }),
  });

  if (!res.ok) return showToast(res.error);
  populateAdminDrawer(res.data.ticket, res.data.events);
  showToast(`Ticket ${ticket.ticket_id} updated to ${res.data.ticket.status}.`);
  loadAdminTickets();
  loadAdminDashboard();
}

async function loadAdminRatings() {
  const star = document.getElementById("adminRatingsFilterStar")?.value || "";
  const q = document.getElementById("adminRatingsSearch")?.value.trim() || "";
  const params = new URLSearchParams();
  if (star) params.set("rating", star);
  if (q) params.set("q", q);

  const res = await safeJsonFetch(`/api/admin/ratings?${params.toString()}`);
  if (!res.ok) return;

  const { average_rating, total_ratings, distribution, ratings } = res.data;
  document.getElementById("adminRatingsAvg").textContent =
    average_rating != null ? `${average_rating.toFixed(2)} / 5` : "—";
  document.getElementById("adminRatingsStars").innerHTML = renderStarsInline(average_rating || 0);
  document.getElementById("adminRatingsTotal").textContent = `${total_ratings} total rating${total_ratings === 1 ? "" : "s"}`;

  const distWrap = document.getElementById("adminRatingsDist");
  const maxC = Math.max(...Object.values(distribution || {}), 1);
  distWrap.innerHTML = ["5", "4", "3", "2", "1"]
    .map((starKey) => {
      const cnt = distribution?.[starKey] || 0;
      const pct = Math.round((cnt / maxC) * 100);
      return `
        <div class="dist-row">
          <span class="mono">${starKey} ★</span>
          <div class="bar-track"><div class="bar-fill fill-gold" style="transform:scaleX(${(pct / 100).toFixed(4)});"></div></div>
          <span class="mono">${cnt}</span>
        </div>
      `;
    })
    .join("");

  const tbody = document.getElementById("adminRatingsTbody");
  if (!ratings.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">No service ratings found.</td></tr>`;
    return;
  }

  tbody.innerHTML = ratings
    .map(
      (r) => `
        <tr>
          <td data-label="Ticket" class="mono"><strong>${escapeHtml(r.ticket_id)}</strong></td>
          <td data-label="Customer">
            <div>${escapeHtml(r.customer_name)}</div>
            <div class="sub-meta">${escapeHtml(r.customer_email)}</div>
          </td>
          <td data-label="Rating">${renderStarsInline(r.service_rating)}</td>
          <td data-label="Comment">${escapeHtml(r.rating_comment || "—")}</td>
          <td data-label="Priority"><span class="badge ${priorityBadgeClass(r.priority)}">${escapeHtml(r.priority)}</span></td>
          <td data-label="Rated At" class="mono sub-meta">${escapeHtml(r.rated_at || "—")}</td>
        </tr>
      `
    )
    .join("");
}

async function loadAdminActivity() {
  const action = document.getElementById("adminActivityFilterAction")?.value || "";
  const q = document.getElementById("adminActivitySearch")?.value.trim() || "";
  const params = new URLSearchParams();
  if (action) params.set("action", action);
  if (q) params.set("q", q);

  const res = await safeJsonFetch(`/api/admin/activity?${params.toString()}`);
  if (!res.ok) return;

  const tbody = document.getElementById("adminActivityTbody");
  const events = res.data.events || [];
  if (!events.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">No activity events recorded yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = events
    .map(
      (ev) => `
        <tr>
          <td data-label="Time" class="mono sub-meta">${escapeHtml(ev.timestamp)}</td>
          <td data-label="Ticket" class="mono"><strong>${escapeHtml(ev.ticket_id)}</strong></td>
          <td data-label="Actor">${escapeHtml(ev.actor)}</td>
          <td data-label="Action"><span class="badge badge-tone">${escapeHtml(ev.action)}</span></td>
          <td data-label="Transition">${escapeHtml(ev.from_status)} &rarr; <strong>${escapeHtml(ev.to_status)}</strong></td>
          <td data-label="Note">${escapeHtml(ev.note || "—")}</td>
        </tr>
      `
    )
    .join("");
}

/* ==================== LIVE CHARACTER COUNTERS ==================== */
function updateCharCounter(inputId, counterId, maxLen) {
  const input = document.getElementById(inputId);
  const counter = document.getElementById(counterId);
  if (!input || !counter) return;
  const len = input.value.length;
  counter.textContent = `${len} / ${maxLen}`;
  counter.classList.toggle("over-limit", len > maxLen);
}

/* ==================== EVENT WIRING ==================== */
function switchAuthTab(mode) {
  const tabs = [
    ["login", "showLoginTab", "loginForm"],
    ["register", "showRegisterTab", "registerForm"],
    ["admin", "showAdminLoginTab", "adminLoginForm"],
  ];
  tabs.forEach(([key, tabId, formId]) => {
    const active = key === mode;
    const tabEl = document.getElementById(tabId);
    const formEl = document.getElementById(formId);
    if (tabEl) {
      tabEl.classList.toggle("active", active);
      tabEl.setAttribute("aria-selected", active ? "true" : "false");
    }
    if (formEl) formEl.style.display = active ? "block" : "none";
  });
}

window.addEventListener("DOMContentLoaded", () => {
  // Auth tab switching
  document.getElementById("showLoginTab")?.addEventListener("click", () => switchAuthTab("login"));
  document.getElementById("showRegisterTab")?.addEventListener("click", () => switchAuthTab("register"));
  document.getElementById("showAdminLoginTab")?.addEventListener("click", () => switchAuthTab("admin"));

  // Customer Login
  document.getElementById("loginForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = e.currentTarget.querySelector('button[type="submit"]');
    setButtonLoading(btn, true);
    const email = document.getElementById("loginEmail").value;
    const password = document.getElementById("loginPassword").value;
    const res = await safeJsonFetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    setButtonLoading(btn, false);
    if (!res.ok) return showToast(res.error);
    setAuthenticatedUI(res.data.user);
    if (res.data.email_receipt) openEmailsModal([res.data.email_receipt]);
    showToast("Signed in to SolveX.");
  });

  // Customer Registration
  document.getElementById("registerForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = e.currentTarget.querySelector('button[type="submit"]');
    setButtonLoading(btn, true);
    const name = document.getElementById("regName").value;
    const email = document.getElementById("regEmail").value;
    const password = document.getElementById("regPassword").value;
    const res = await safeJsonFetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password }),
    });
    setButtonLoading(btn, false);
    if (!res.ok) return showToast(res.error);
    setAuthenticatedUI(res.data.user);
    showToast("SolveX account created.");
  });

  // Admin Login
  document.getElementById("adminLoginForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = e.currentTarget.querySelector('button[type="submit"]');
    setButtonLoading(btn, true);
    const email = document.getElementById("adminEmail").value;
    const password = document.getElementById("adminPassword").value;
    const res = await safeJsonFetch("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    setButtonLoading(btn, false);
    if (!res.ok) return showToast(res.error);
    setAuthenticatedUI(res.data.user);
    showToast("Signed in to SolveX Admin Console.");
  });

  // Sign Out
  document.getElementById("logoutBtn")?.addEventListener("click", async () => {
    await safeJsonFetch("/api/auth/logout", { method: "POST" });
    setAuthenticatedUI(null);
    showToast("Signed out of SolveX.");
  });

  // Customer & Admin Navigation
  document.querySelectorAll("#mainNav .nav-btn, #adminNav .nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchPage(btn.dataset.page));
  });

  document.getElementById("jumpToTriageBtn")?.addEventListener("click", () => switchPage("triagePage"));
  document.getElementById("jumpToObservatoryBtn")?.addEventListener("click", () => switchPage("observatoryPage"));

  // Sample chips on File Complaint (no Severity/Urgency)
  document.querySelectorAll(".chip[data-sample]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const [txt, cat, tier] = chip.dataset.sample.split("|");
      [
        ["complaintText", txt],
        ["complaintType", cat],
        ["customerTier", tier],
      ].forEach(([id, val]) => {
        const el = document.getElementById(id);
        if (!el || !val) return;
        el.value = val;
        el.classList.remove("flash-fill");
        void el.offsetWidth;
        el.classList.add("flash-fill");
      });
      updateCharCounter("complaintText", "complaintTextCount", 2000);
    });
  });

  // Live Character Counters
  document.getElementById("complaintText")?.addEventListener("input", () =>
    updateCharCounter("complaintText", "complaintTextCount", 2000)
  );
  document.getElementById("productReview")?.addEventListener("input", () =>
    updateCharCounter("productReview", "productReviewCount", 500)
  );
  document.getElementById("ratingComment")?.addEventListener("input", () =>
    updateCharCounter("ratingComment", "ratingCommentCount", 300)
  );
  document.getElementById("modalRatingComment")?.addEventListener("input", () =>
    updateCharCounter("modalRatingComment", "modalRatingCommentCount", 300)
  );
  document.getElementById("cancelReasonInput")?.addEventListener("input", () =>
    updateCharCounter("cancelReasonInput", "cancelReasonCount", 300)
  );

  // File Complaint Form & Preview
  document.getElementById("triageForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    submitTriage(true);
  });
  document.getElementById("quickPreviewBtn")?.addEventListener("click", () => submitTriage(false));

  // Star Rating Controls
  inlineStarControl = setupStarGroup("ratingStarsGroup", (val) => {
    APP_STATE.inlineRatingValue = val;
  });
  modalStarControl = setupStarGroup("modalRatingStarsGroup", (val) => {
    APP_STATE.modalRatingValue = val;
  });

  document.getElementById("submitRatingBtn")?.addEventListener("click", async () => {
    const comment = document.getElementById("ratingComment").value;
    await submitTicketRating(APP_STATE.lastFiledTicketId, APP_STATE.inlineRatingValue, comment, () => {
      document.getElementById("ratingFormWrap").style.display = "none";
      const ty = document.getElementById("ratingThankYou");
      ty.style.display = "flex";
      if (window.Motion) window.Motion.animateCheckmark(ty);
    });
  });

  document.getElementById("skipRatingBtn")?.addEventListener("click", () => {
    document.getElementById("ratingCard").style.display = "none";
    showToast("You can rate this ticket anytime from My Tickets.");
  });

  document.getElementById("modalSubmitRatingBtn")?.addEventListener("click", async () => {
    const comment = document.getElementById("modalRatingComment").value;
    await submitTicketRating(APP_STATE.modalRatingTicketId, APP_STATE.modalRatingValue, comment, () => {
      closeModal("rateModal");
    });
  });

  // Delegated actions inside Customer My Tickets table
  document.getElementById("ticketsTbody")?.addEventListener("click", (e) => {
    const rateBtn = e.target.closest(".rate-later-btn");
    if (rateBtn) {
      openRateLaterModal(rateBtn.dataset.ticket);
      return;
    }
    const cancelBtn = e.target.closest(".cust-cancel-btn");
    if (cancelBtn) {
      openCancelModal("customer", cancelBtn.dataset.ticket);
    }
  });

  // Cancel confirmation modal submit
  document.getElementById("confirmCancelBtn")?.addEventListener("click", async () => {
    const ctx = APP_STATE.cancelContext;
    if (!ctx) return;
    const reason = document.getElementById("cancelReasonInput").value.trim();
    if (reason.length < 3 || reason.length > 300) {
      showToast("Cancellation reason must be between 3 and 300 characters.");
      return;
    }

    if (ctx.mode === "customer") {
      const res = await safeJsonFetch(`/api/tickets/${encodeURIComponent(ctx.ticketId)}/cancel`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason }),
      });
      if (!res.ok) return showToast(res.error);
      closeModal("cancelModal");
      showToast(`Ticket ${ctx.ticketId} cancelled.`);
      loadTickets();
    } else if (ctx.mode === "admin") {
      closeModal("cancelModal");
      await runAdminTicketAction("cancel", reason);
    }
  });

  // Sent Emails Modal
  document.getElementById("openEmailsBtn")?.addEventListener("click", async () => {
    const res = await safeJsonFetch("/api/emails");
    if (!res.ok) return showToast(res.error);
    openEmailsModal(res.data.emails || []);
  });

  // Modal Close Controls
  document.getElementById("closeEmailsBtn")?.addEventListener("click", () => closeModal("emailsModal"));
  document.getElementById("closeRateModalBtn")?.addEventListener("click", () => closeModal("rateModal"));
  document.getElementById("closeCancelModalBtn")?.addEventListener("click", () => closeModal("cancelModal"));
  ["emailsModal", "rateModal", "cancelModal"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", (e) => {
      if (e.target.id === id) closeModal(id);
    });
  });

  // Admin Ticket Filters, Search, Pagination & CSV Export
  let searchDebounce = null;
  const triggerAdminFilterReload = () => {
    APP_STATE.adminPage = 1;
    loadAdminTickets();
  };

  document.getElementById("adminSearchInput")?.addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(triggerAdminFilterReload, 220);
  });
  ["adminFilterStatus", "adminFilterPriority", "adminFilterCategory", "adminFilterRating", "adminSortSelect"].forEach(
    (id) => {
      document.getElementById(id)?.addEventListener("change", triggerAdminFilterReload);
    }
  );
  document.getElementById("adminResetFiltersBtn")?.addEventListener("click", () => {
    document.getElementById("adminSearchInput").value = "";
    document.getElementById("adminFilterStatus").value = "";
    document.getElementById("adminFilterPriority").value = "";
    document.getElementById("adminFilterCategory").value = "";
    document.getElementById("adminFilterRating").value = "";
    document.getElementById("adminSortSelect").value = "newest";
    triggerAdminFilterReload();
  });

  document.getElementById("adminPrevPageBtn")?.addEventListener("click", () => {
    if (APP_STATE.adminPage > 1) {
      APP_STATE.adminPage -= 1;
      loadAdminTickets();
    }
  });
  document.getElementById("adminNextPageBtn")?.addEventListener("click", () => {
    if (APP_STATE.adminPage < APP_STATE.adminTotalPages) {
      APP_STATE.adminPage += 1;
      loadAdminTickets();
    }
  });

  document.getElementById("adminExportCsvBtn")?.addEventListener("click", () => {
    const params = buildAdminFilterParams(false);
    window.location.href = `/api/admin/tickets/export?${params.toString()}`;
  });

  // Admin Tickets Row Click / Enter to open Detail Drawer
  const adminTbody = document.getElementById("adminTicketsTbody");
  adminTbody?.addEventListener("click", (e) => {
    const row = e.target.closest("tr[data-ticket-id]");
    if (row) openAdminTicketDrawer(row.dataset.ticketId);
  });
  adminTbody?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      const row = e.target.closest("tr[data-ticket-id]");
      if (row) {
        e.preventDefault();
        openAdminTicketDrawer(row.dataset.ticketId);
      }
    }
  });

  // Admin Drawer Close & Action Buttons
  document.getElementById("closeDrawerBtn")?.addEventListener("click", () => {
    if (window.Motion) window.Motion.closeDrawer("ticketDrawerBackdrop");
  });
  document.getElementById("ticketDrawerBackdrop")?.addEventListener("click", (e) => {
    if (e.target.id === "ticketDrawerBackdrop" && window.Motion) {
      window.Motion.closeDrawer("ticketDrawerBackdrop");
    }
  });

  document.getElementById("drawerActionAccept")?.addEventListener("click", () => runAdminTicketAction("accept"));
  document.getElementById("drawerActionEscalate")?.addEventListener("click", () => runAdminTicketAction("escalate"));
  document.getElementById("drawerActionResolve")?.addEventListener("click", () => runAdminTicketAction("resolve"));
  document.getElementById("drawerActionCancel")?.addEventListener("click", () => {
    if (APP_STATE.activeDrawerTicket) {
      openCancelModal("admin", APP_STATE.activeDrawerTicket.ticket_id);
    }
  });

  // Admin Ratings & Activity Filters
  let ratingsDebounce = null;
  document.getElementById("adminRatingsFilterStar")?.addEventListener("change", loadAdminRatings);
  document.getElementById("adminRatingsSearch")?.addEventListener("input", () => {
    clearTimeout(ratingsDebounce);
    ratingsDebounce = setTimeout(loadAdminRatings, 220);
  });

  let activityDebounce = null;
  document.getElementById("adminActivityFilterAction")?.addEventListener("change", loadAdminActivity);
  document.getElementById("adminActivitySearch")?.addEventListener("input", () => {
    clearTimeout(activityDebounce);
    activityDebounce = setTimeout(loadAdminActivity, 220);
  });

  // Global Escape handler for modals & drawer
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    closeModal("emailsModal");
    closeModal("rateModal");
    closeModal("cancelModal");
    if (window.Motion) window.Motion.closeDrawer("ticketDrawerBackdrop");
  });

  // Initial Session Bootstrap
  (async () => {
    const res = await safeJsonFetch("/api/auth/me");
    if (res.ok && res.data.authenticated) {
      setAuthenticatedUI(res.data.user);
    } else {
      setAuthenticatedUI(null);
    }
  })();
});