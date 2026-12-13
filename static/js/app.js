/* ==========================================================================
   RHPTPS — client script (multi-page)
   Loaded on every page; each template calls its own init*Page() function
   on DOMContentLoaded. Navigation between pages is real browser
   navigation (<a href>, location.href) — nothing here does client-side
   routing.
   ========================================================================== */

// ---- utils ---------------------------------------------------------------

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, attrs = {}, children = []) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of [].concat(children)) {
    if (c == null) continue;
    node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return node;
};

function formatNaira(amount) {
  const n = Number(amount);
  const [whole, cents] = n.toFixed(2).split(".");
  return { whole: Number(whole).toLocaleString("en-NG"), cents };
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-NG", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function shortId(id) {
  if (!id) return "—";
  return id.length > 12 ? `${id.slice(0, 8)}…` : id;
}

async function copyToClipboard(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    const original = button.textContent;
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = original; }, 1200);
  } catch {
    toast("Couldn't copy — select and copy manually", "error");
  }
}

function idempotencyKey() {
  return crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
}

function animateCount(node, to, { prefix = "\u20a6", duration = 700 } = {}) {
  const start = performance.now();
  function frame(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const value = to * eased;
    const { whole, cents } = formatNaira(value);
    node.innerHTML = `${prefix}${whole}<span class="cents">.${cents}</span>`;
    if (t < 1) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

// ---- toasts ----------------------------------------------------------------

function toast(message, kind = "default") {
  const stack = $("#toast-stack");
  if (!stack) return;
  const node = el("div", { class: `toast ${kind === "error" ? "toast-error" : kind === "success" ? "toast-success" : ""}` }, message);
  stack.appendChild(node);
  setTimeout(() => {
    node.classList.add("leaving");
    setTimeout(() => node.remove(), 180);
  }, 3200);
}

// ---- session -----------------------------------------------------------------

const Session = {
  get token() { return localStorage.getItem("rhptps_token"); },
  get role() { return localStorage.getItem("rhptps_role"); },
  get id() { return localStorage.getItem("rhptps_id"); },
  get name() { return localStorage.getItem("rhptps_name"); },
  set({ access, role, id, full_name }) {
    localStorage.setItem("rhptps_token", access);
    localStorage.setItem("rhptps_role", role);
    localStorage.setItem("rhptps_id", id);
    localStorage.setItem("rhptps_name", full_name || "");
  },
  clear() {
    ["rhptps_token", "rhptps_role", "rhptps_id", "rhptps_name"].forEach(k => localStorage.removeItem(k));
  },
};

const HOME_BY_ROLE = { rider: "/ride", driver: "/driver", admin: "/admin" };

// ---- api client ----------------------------------------------------------------

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && Session.token) headers["Authorization"] = `Bearer ${Session.token}`;

  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }

  if (!res.ok) {
    if (res.status === 401 && auth) {
      Session.clear();
      location.href = "/login";
    }
    const message = (data && (data.errors ? data.errors.join("; ") : data.detail)) || `Request failed (${res.status})`;
    throw Object.assign(new Error(message), { status: res.status, data });
  }
  return data;
}

// ---- sidebar chrome (runs on every dashboard page) --------------------------------

function initSidebarChrome() {
  const sidebar = $("#sidebar");
  if (!sidebar) return; // auth pages have no sidebar

  const nameNode = $("#user-name");
  const avatarNode = $("#user-avatar");
  if (nameNode) nameNode.textContent = Session.name || Session.id || "Account";
  if (avatarNode) avatarNode.textContent = (Session.name || "?").trim().charAt(0).toUpperCase() || "?";

  const openBtn = $("#sidebar-open");
  const closeBtn = $("#sidebar-close");
  const backdrop = $("#sidebar-backdrop");
  const open = () => { sidebar.classList.add("open"); backdrop.classList.add("open"); };
  const close = () => { sidebar.classList.remove("open"); backdrop.classList.remove("open"); };
  if (openBtn) openBtn.addEventListener("click", open);
  if (closeBtn) closeBtn.addEventListener("click", close);
  if (backdrop) backdrop.addEventListener("click", close);

  const logoutLink = $("#logout-link");
  if (logoutLink) {
    logoutLink.addEventListener("click", (e) => {
      e.preventDefault();
      Session.clear();
      location.href = "/login";
    });
  }
}

document.addEventListener("DOMContentLoaded", initSidebarChrome);

// ==========================================================================
// Auth pages
// ==========================================================================

function initLoginPage() {
  if (new URLSearchParams(location.search).get("registered")) {
    $("#registered-banner").style.display = "";
  }

  const form = $("#login-form");
  const errorBox = $("#login-error");
  const submitBtn = $("#login-submit");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner"></span> Logging in…';
    try {
      const data = await api("/api/auth/login", {
        method: "POST", auth: false,
        body: { email: $("#login-email").value, password: $("#login-password").value },
      });
      Session.set(data);
      location.href = HOME_BY_ROLE[data.role] || "/login";
    } catch (err) {
      errorBox.innerHTML = "";
      errorBox.appendChild(document.createTextNode(err.message));
      if (err.status === 403) {
        errorBox.appendChild(el("div", { class: "mt-6" }, [
          el("a", { href: "/support?reason=suspended", class: "btn btn-sm" }, "Contact support"),
        ]));
      }
      errorBox.style.display = "";
      submitBtn.disabled = false;
      submitBtn.textContent = "Log in";
    }
  });
}

function initRegisterPage() {
  const form = $("#register-form");
  const errorBox = $("#register-error");
  const submitBtn = $("#register-submit");

  // Preselect the role if the welcome page linked here with ?role=rider/driver
  const presetRole = new URLSearchParams(location.search).get("role");
  if (presetRole === "rider" || presetRole === "driver") {
    $("#register-role").value = presetRole;
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner"></span> Creating…';
    try {
      await api("/api/auth/register", {
        method: "POST", auth: false,
        body: {
          role: $("#register-role").value,
          full_name: $("#register-name").value,
          email: $("#register-email").value,
          phone_number: $("#register-phone").value,
          password: $("#register-password").value,
        },
      });
      // Requested behaviour: registering takes you straight to the login
      // page (a real navigation, not an in-place message) to sign in.
      location.href = "/login?registered=1";
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.style.display = "";
      submitBtn.disabled = false;
      submitBtn.textContent = "Create account";
    }
  });
}

// ==========================================================================
// Rider pages
// ==========================================================================

// ==========================================================================
// Support page (public)
// ==========================================================================

function initSupportPage() {
  const preset = new URLSearchParams(location.search).get("reason");
  if (preset === "suspended" || preset === "payment" || preset === "other") {
    $("#support-reason").value = preset;
  }

  const form = $("#support-form");
  const successBox = $("#support-success");
  const errorBox = $("#support-error");
  const submitBtn = $("#support-submit");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    successBox.style.display = "none";
    errorBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner"></span> Sending…';
    try {
      await api("/api/support", {
        method: "POST", auth: false,
        body: {
          full_name: $("#support-name").value,
          email: $("#support-email").value,
          reason: $("#support-reason").value,
          message: $("#support-message").value,
        },
      });
      successBox.textContent = "Message received — we'll get back to you by email.";
      successBox.style.display = "";
      form.reset();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.style.display = "";
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Send message";
    }
  });
}

function initRidePage() {
  const driverSelect = $("#driver-select");
  const form = $("#ride-form");
  const submitBtn = $("#ride-submit");
  const resultArea = $("#fare-result");

  loadDrivers();

  async function loadDrivers() {
    try {
      const drivers = await api("/api/drivers");
      driverSelect.innerHTML = "";
      if (!drivers.length) {
        driverSelect.appendChild(el("option", { value: "", disabled: "", selected: "" }, "No drivers registered yet"));
        return;
      }
      driverSelect.appendChild(el("option", { value: "", disabled: "", selected: "" }, "Select a driver"));
      drivers.forEach(d => {
        const label = `${d.full_name}${d.vehicle_reg_number ? " — " + d.vehicle_reg_number : ""}`;
        driverSelect.appendChild(el("option", { value: d.driver_id }, label));
      });
      submitBtn.disabled = false;
    } catch (err) {
      toast(err.message, "error");
    }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!driverSelect.value) { toast("Pick a driver first", "error"); return; }
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner"></span> Computing fare…';
    try {
      const ride = await api("/api/rides", {
        method: "POST",
        body: {
          driver_id: driverSelect.value,
          distance_km: parseFloat($("#distance").value),
          duration_minutes: parseInt($("#duration").value, 10),
          pickup_location: $("#pickup").value,
          dropoff_location: $("#dropoff").value,
          payment_method: $("#method").value,
        },
      });
      renderFareAndPay(resultArea, ride);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Complete trip";
    }
  });
}

function renderFareAndPay(container, ride) {
  container.innerHTML = "";
  const isTransfer = ride.payment_method === "transfer" && ride.virtual_account;

  const amountNode = el("div", { class: "fare-hero__amount num" }, "\u20a60");
  const hero = el("div", { class: "fare-hero" }, [
    el("div", { class: "fare-hero__label" }, "Fare due"),
    amountNode,
  ]);

  const steps = [
    { label: "Requested" }, { label: isTransfer ? "Verifying" : "Authorising" }, { label: "Captured" },
  ];
  const stepEls = steps.map((s, i) => el("div", { class: `stepper__step ${i === 0 ? "done" : ""}` }, [
    el("div", { class: "stepper__dot" }, String(i + 1)),
    el("div", { class: "stepper__label" }, s.label),
  ]));
  const stepper = el("div", { class: "stepper" }, stepEls);

  const cardChildren = [hero];

  if (isTransfer) {
    const va = ride.virtual_account;
    cardChildren.push(el("div", { class: "banner banner-info", style: "margin-bottom:20px" }, [
      el("p", { style: "font-weight:600;margin-bottom:8px" }, "Transfer the fare to this sandbox account"),
      el("div", { class: "copy-field", style: "margin-bottom:8px" }, [
        el("code", {}, `${va.bank}`),
      ]),
      el("div", { class: "copy-field", style: "margin-bottom:8px" }, [
        el("code", {}, va.account_number),
        el("button", { class: "btn btn-sm", onclick: (e) => copyToClipboard(va.account_number, e.target) }, "Copy"),
      ]),
      el("div", { class: "copy-field" }, [
        el("code", {}, va.account_name),
      ]),
      el("p", { class: "text-sm", style: "margin-top:10px;font-weight:600" }, "\u26a0\ufe0f Sandbox account — this is a simulation. Do not send real money."),
    ]));
  }

  const payBtn = el("button", { class: "btn btn-amber btn-block", onclick: onPay }, isTransfer ? "I have paid" : "Pay now");
  const statusArea = el("div", { class: "mt-6" });
  cardChildren.push(stepper, payBtn, statusArea);

  const card = el("div", { class: "card" }, cardChildren);
  container.appendChild(card);
  animateCount(amountNode, parseFloat(ride.fare_amount));

  async function onPay() {
    payBtn.disabled = true;
    payBtn.innerHTML = `<span class="spinner"></span> ${isTransfer ? "Verifying transfer…" : "Authorising…"}`;
    stepEls[1].classList.add("active");

    try {
      const txn = await api(`/api/payments/${ride.ride_id}/capture`, {
        method: "POST",
        body: { idempotency_key: idempotencyKey() },
      });

      if (txn.mode === "redirect") {
        // Real Paystack flow: leave our site for Paystack's secure
        // hosted checkout. They redirect back to /payment-result.
        statusArea.innerHTML = "";
        statusArea.appendChild(el("div", { class: "banner banner-info" }, "Redirecting you to the secure payment page…"));
        location.href = txn.authorization_url;
        return;
      }

      stepEls[1].classList.remove("active");

      if (txn.status === "success") {
        stepEls[1].classList.add("done");
        stepEls[2].classList.add("done", "active");
        setTimeout(() => stepEls[2].classList.remove("active"), 900);
        statusArea.innerHTML = "";
        statusArea.appendChild(el("div", { class: "banner banner-success" }, [
          el("p", {}, `Payment captured. Transaction ${shortId(txn.transaction_id)} is ready to view.`),
          el("div", { class: "copy-field mt-6" }, [
            el("code", {}, txn.transaction_id),
            el("button", { class: "btn btn-sm", onclick: (e) => copyToClipboard(txn.transaction_id, e.target) }, "Copy"),
          ]),
          el("a", { href: "/receipts", class: "btn btn-primary mt-6", style: "display:inline-flex" }, "View receipt"),
        ]));
        toast("Payment captured", "success");
        payBtn.style.display = "none";
      } else {
        stepEls[1].classList.add("error");
        statusArea.innerHTML = "";
        statusArea.appendChild(el("div", { class: "banner banner-error" }, isTransfer
          ? "We couldn't verify a transfer for this amount — try again in a moment or choose a different method."
          : "Payment declined by the sandbox gateway — try again or choose a different method."));
        toast("Payment declined", "error");
        payBtn.disabled = false;
        payBtn.textContent = isTransfer ? "I have paid" : "Try again";
      }
    } catch (err) {
      stepEls[1].classList.add("error");
      toast(err.message, "error");
      payBtn.disabled = false;
      payBtn.textContent = isTransfer ? "I have paid" : "Try again";
    }
  }
}

function initPaymentResultPage() {
  const params = new URLSearchParams(location.search);
  const status = params.get("status");
  const transactionId = params.get("transaction_id");
  const body = $("#payment-result-body");
  body.innerHTML = "";

  if (status === "success") {
    body.appendChild(el("div", { class: "card" }, [
      el("div", { class: "fare-hero" }, [
        el("div", { class: "fare-hero__label" }, "Payment confirmed"),
        el("div", { class: "stepper__dot done", style: "width:56px;height:56px;font-size:24px;margin:12px auto" }, "\u2713"),
      ]),
      el("div", { class: "banner banner-success" }, "Verified directly with the payment gateway — your fare has been captured."),
      el("div", { class: "cluster mt-6" }, [
        el("a", { href: "/receipts", class: "btn btn-primary" }, "View receipt"),
        el("a", { href: "/ride", class: "btn" }, "Book another ride"),
      ]),
    ]));
    if (transactionId) {
      const idBox = el("div", { class: "copy-field mt-6" }, [
        el("code", {}, transactionId),
        el("button", { class: "btn btn-sm", onclick: (e) => copyToClipboard(transactionId, e.target) }, "Copy"),
      ]);
      body.firstChild.appendChild(idBox);
    }
  } else if (status === "failed") {
    body.appendChild(el("div", { class: "card" }, [
      el("div", { class: "banner banner-error" }, "The gateway declined this payment, or it wasn't completed. No charge was made."),
      el("a", { href: "/ride", class: "btn btn-primary mt-6", style: "display:inline-flex" }, "Try again"),
    ]));
  } else {
    body.appendChild(el("div", { class: "card" }, [
      el("div", { class: "banner banner-error" }, "We couldn't confirm this payment's status. If you were charged, contact support with your reference."),
      el("div", { class: "cluster mt-6" }, [
        el("a", { href: "/ride", class: "btn" }, "Back to ride"),
        el("a", { href: "/support", class: "btn btn-primary" }, "Contact support"),
      ]),
    ]));
  }
}

function initReceiptsPage() {
  const form = $("#receipt-form");
  const input = $("#receipt-txn-id");
  const resultArea = $("#receipt-result");
  const lookupBtn = $("#receipt-lookup-btn");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = input.value.trim();
    if (!id) return;
    lookupBtn.disabled = true;
    resultArea.innerHTML = '<div class="skeleton" style="height:180px"></div>';
    try {
      const r = await api(`/api/receipts/${id}`);
      resultArea.innerHTML = "";
      resultArea.appendChild(el("div", { class: "card stack", id: "printable-receipt" }, [
        el("div", { class: "print-only-header", style: "display:none" }, [
          el("div", { style: "font-family:var(--font-display);font-weight:700;font-size:18px" }, "RHPTPS — Payment Receipt"),
          el("div", { class: "text-sm text-slate" }, `Receipt for transaction ${id}`),
        ]),
        el("div", { class: "row-item", style: "border:none;padding:0" }, [
          el("div", { class: "row-item__main" }, [el("div", { class: "row-item__title" }, "Fare"), el("div", { class: "row-item__meta" }, r.payment_method)]),
          el("div", { class: "fare-hero__amount num", style: "font-size:30px;margin:0" }, `\u20a6${formatNaira(r.fare_amount).whole}`),
        ]),
        receiptRow("Ride", shortId(r.ride_id)),
        receiptRow("Gateway", r.gateway, "badge-accent"),
        receiptRow("Status", r.status, r.status === "success" ? "badge-success" : "badge-danger"),
        receiptRow("Reference", r.reference),
        receiptRow("Timestamp", formatDate(r.timestamp)),
        el("button", { class: "btn btn-primary no-print mt-6", onclick: () => window.print() }, "Print receipt"),
      ]));
    } catch (err) {
      resultArea.innerHTML = "";
      resultArea.appendChild(el("div", { class: "banner banner-error" }, err.message));
    } finally {
      lookupBtn.disabled = false;
    }
  });
}

function receiptRow(label, value, badgeClass) {
  return el("div", { class: "row-item", style: "border:none;padding:8px 0" }, [
    el("span", { class: "text-slate text-sm" }, label),
    badgeClass ? el("span", { class: `badge ${badgeClass}` }, value) : el("span", { class: "num", style: "font-weight:600" }, value),
  ]);
}

function transactionRow(t, { showRide = false } = {}) {
  return el("div", { class: "row-item" }, [
    el("div", { class: "row-item__main" }, [
      el("div", { class: "row-item__title" }, t.transaction_type),
      el("div", { class: "row-item__meta" }, showRide ? `${shortId(t.payment_id)} · ${formatDate(t.created_at)}` : formatDate(t.created_at)),
    ]),
    el("div", { class: "cluster" }, [
      el("span", { class: "num text-sm", style: "font-weight:600" }, `\u20a6${formatNaira(t.amount).whole}`),
      el("span", { class: `badge ${t.status === "success" ? "badge-success" : "badge-danger"}` }, t.status),
    ]),
  ]);
}

function initHistoryPage() {
  const container = $("#history-list");
  api("/api/transactions").then(txns => {
    container.innerHTML = "";
    if (!txns.length) {
      container.appendChild(el("div", { class: "empty" }, "No trips yet — completed and paid trips will show up here."));
      return;
    }
    const list = el("div", { class: "row-list" });
    txns.forEach(t => list.appendChild(transactionRow(t)));
    container.appendChild(list);
  }).catch(err => { container.innerHTML = ""; toast(err.message, "error"); });
}

// ==========================================================================
// Driver pages
// ==========================================================================

function initDriverOverviewPage() {
  const idField = $("#driver-id-field");
  if (idField) idField.textContent = Session.id;

  const statTrips = $("#stat-trips");
  const statSuccess = $("#stat-success");
  const statPending = $("#stat-pending");
  const recentList = $("#recent-activity");
  const notifList = $("#driver-notifications");
  const markReadBtn = $("#mark-read-btn");

  api("/api/transactions").then(txns => {
    if (statTrips) statTrips.textContent = String(txns.length);
    if (statSuccess) statSuccess.textContent = String(txns.filter(t => t.status === "success").length);
    if (statPending) statPending.textContent = String(txns.filter(t => t.status !== "success").length);

    if (recentList) {
      recentList.innerHTML = "";
      if (!txns.length) {
        recentList.appendChild(el("div", { class: "empty" }, "No trips completed yet."));
      } else {
        const list = el("div", { class: "row-list" });
        txns.slice(0, 5).forEach(t => list.appendChild(transactionRow(t)));
        recentList.appendChild(list);
      }
    }
  }).catch(err => toast(err.message, "error"));

  function loadNotifications() {
    api("/api/notifications").then(items => {
      notifList.innerHTML = "";
      if (!items.length) {
        notifList.appendChild(el("div", { class: "empty" }, "No notifications yet."));
        return;
      }
      const list = el("div", { class: "row-list" });
      items.forEach(n => {
        list.appendChild(el("div", { class: "row-item" }, [
          el("div", { class: "row-item__main" }, [
            el("div", { class: "row-item__title" }, [
              !n.is_read ? el("span", { class: "badge badge-danger", style: "margin-right:8px" }, "new") : null,
              n.title,
            ]),
            el("div", { class: "text-sm text-slate", style: "max-width:52ch" }, n.message),
            el("div", { class: "row-item__meta" }, formatDate(n.created_at)),
          ]),
        ]));
      });
      notifList.appendChild(list);
    }).catch(err => { notifList.innerHTML = ""; toast(err.message, "error"); });
  }

  if (markReadBtn) {
    markReadBtn.addEventListener("click", async () => {
      try {
        await api("/api/notifications/mark-read", { method: "POST" });
        loadNotifications();
        toast("Marked as read", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  if (notifList) loadNotifications();
}

function initDriverTripsPage() {
  const container = $("#driver-trips-list");
  api("/api/transactions").then(txns => {
    container.innerHTML = "";
    if (!txns.length) {
      container.appendChild(el("div", { class: "empty" }, "No trips yet."));
      return;
    }
    const list = el("div", { class: "row-list" });
    txns.forEach(t => list.appendChild(transactionRow(t)));
    container.appendChild(list);
  }).catch(err => { container.innerHTML = ""; toast(err.message, "error"); });
}

// ==========================================================================
// Admin pages
// ==========================================================================

let txnChartInstance = null;
function drawTxnChart(canvasId, txns) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || typeof Chart === "undefined") return;
  const counts = { success: 0, failed: 0, pending: 0 };
  txns.forEach(t => { counts[t.status] = (counts[t.status] || 0) + 1; });

  if (txnChartInstance) txnChartInstance.destroy();
  txnChartInstance = new Chart(ctx, {
    type: "bar",
    data: {
      labels: ["Success", "Failed", "Pending"],
      datasets: [{
        data: [counts.success, counts.failed, counts.pending],
        backgroundColor: ["#34f5a0", "#ff3b69", "#ffc542"],
        borderRadius: 8,
        maxBarThickness: 56,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0, color: "#99a2bd" }, grid: { color: "rgba(255,255,255,0.08)" } },
        x: { ticks: { color: "#99a2bd" }, grid: { display: false } },
      },
    },
  });
}

function initAdminOverviewPage() {
  Promise.all([
    api("/api/admin/fraud-alerts"),
    api("/api/transactions"),
  ]).then(([alerts, txns]) => {
    const failed = txns.filter(t => t.status === "failed").length;
    const failedRate = txns.length ? `${Math.round((100 * failed) / txns.length)}%` : "0%";
    $("#stat-alerts").textContent = String(alerts.length);
    $("#stat-txns").textContent = String(txns.length);
    $("#stat-failed").textContent = failedRate;
    drawTxnChart("txn-chart", txns);
  }).catch(err => toast(err.message, "error"));
}

function initAdminFraudPage() {
  const container = $("#fraud-alerts-list");

  function alertRow(a) {
    const row = el("div", { class: "row-item" }, [
      el("div", { class: "row-item__main" }, [
        el("div", { class: "row-item__title" }, a.rule_triggered.split(",").join(" + ")),
        el("div", { class: "row-item__meta" }, `risk ${a.risk_score}`),
      ]),
      el("div", { class: "row-item__actions" }, [
        el("button", { class: "btn btn-sm", onclick: () => review(a.alert_id, "cleared", row) }, "Clear"),
        el("button", { class: "btn btn-sm", onclick: () => review(a.alert_id, "confirmed_fraud", row) }, "Confirm fraud"),
      ]),
    ]);
    return row;
  }

  async function review(alertId, status, row) {
    row.style.opacity = "0.5";
    try {
      await api(`/api/admin/fraud-alerts/${alertId}`, { method: "PATCH", body: { review_status: status } });
      toast(status === "cleared" ? "Alert cleared" : "Marked as fraud", "success");
      row.remove();
      if (!container.querySelector(".row-item")) {
        container.innerHTML = "";
        container.appendChild(el("div", { class: "empty" }, "No open fraud alerts right now."));
      }
    } catch (err) {
      row.style.opacity = "1";
      toast(err.message, "error");
    }
  }

  api("/api/admin/fraud-alerts").then(alerts => {
    container.innerHTML = "";
    if (!alerts.length) {
      container.appendChild(el("div", { class: "empty" }, "No open fraud alerts right now."));
      return;
    }
    alerts.forEach(a => container.appendChild(alertRow(a)));
  }).catch(err => { container.innerHTML = ""; toast(err.message, "error"); });
}

function initAdminPayoutsPage() {
  const container = $("#payouts-list");
  api("/api/admin/payouts").then(payouts => {
    container.innerHTML = "";
    if (!payouts.length) {
      container.appendChild(el("div", { class: "empty" }, "No captured payments yet."));
      return;
    }
    const list = el("div", { class: "row-list" });
    payouts.forEach(p => list.appendChild(el("div", { class: "row-item" }, [
      el("div", { class: "row-item__main" }, [el("div", { class: "row-item__title" }, p.driver_name)]),
      el("div", { class: "cluster" }, [
        el("span", { class: "text-sm text-slate" }, `Pending \u20a6${p.pending_amount.toLocaleString("en-NG")}`),
        el("span", { class: "badge badge-neutral" }, `Settled \u20a6${p.settled_amount.toLocaleString("en-NG")}`),
      ]),
    ])));
    container.appendChild(list);
  }).catch(err => { container.innerHTML = ""; toast(err.message, "error"); });
}

function initAdminSupportPage() {
  const container = $("#support-tickets-list");

  function ticketRow(t) {
    const actions = [];
    if (t.status === "open") {
      if (t.reason === "suspended") {
        actions.push(el("button", { class: "btn btn-sm btn-primary", onclick: () => reactivate(t.ticket_id, t.email, row) }, "Reactivate account"));
      }
      actions.push(el("button", { class: "btn btn-sm", onclick: () => resolve(t.ticket_id, row) }, "Mark resolved"));
    } else {
      actions.push(el("span", { class: "badge badge-success" }, "resolved"));
    }

    const row = el("div", { class: "row-item" }, [
      el("div", { class: "row-item__main" }, [
        el("div", { class: "row-item__title" }, `${t.full_name} — ${t.reason}`),
        el("div", { class: "text-sm text-slate", style: "max-width:56ch" }, t.message),
        el("div", { class: "row-item__meta" }, `${t.email} · ${formatDate(t.created_at)}`),
      ]),
      el("div", { class: "row-item__actions" }, actions),
    ]);
    return row;
  }

  async function resolve(ticketId, row) {
    row.style.opacity = "0.5";
    try {
      await api(`/api/admin/support-tickets/${ticketId}`, { method: "PATCH", body: { status: "resolved" } });
      toast("Ticket marked resolved", "success");
      row.remove();
      if (!container.querySelector(".row-item")) {
        container.innerHTML = "";
        container.appendChild(el("div", { class: "empty" }, "No open support tickets."));
      }
    } catch (err) {
      row.style.opacity = "1";
      toast(err.message, "error");
    }
  }

  async function reactivate(ticketId, email, row) {
    row.style.opacity = "0.5";
    try {
      const result = await api(`/api/admin/support-tickets/${ticketId}`, {
        method: "PATCH", body: { status: "resolved", reactivate_rider: true },
      });
      const r = result.reactivation;
      if (!r || !r.found) {
        toast(`No rider account found for ${email}`, "error");
      } else if (!r.was_suspended) {
        toast("That rider's account wasn't suspended", "default");
      } else {
        toast("Rider reactivated and notified by email", "success");
      }
      row.remove();
      if (!container.querySelector(".row-item")) {
        container.innerHTML = "";
        container.appendChild(el("div", { class: "empty" }, "No open support tickets."));
      }
    } catch (err) {
      row.style.opacity = "1";
      toast(err.message, "error");
    }
  }

  api("/api/admin/support-tickets").then(tickets => {
    container.innerHTML = "";
    if (!tickets.length) {
      container.appendChild(el("div", { class: "empty" }, "No open support tickets."));
      return;
    }
    tickets.forEach(t => container.appendChild(ticketRow(t)));
  }).catch(err => { container.innerHTML = ""; toast(err.message, "error"); });
}

function initAdminTransactionsPage() {
  const tbody = $("#admin-txns-tbody");
  api("/api/transactions").then(txns => {
    tbody.innerHTML = "";
    if (!txns.length) {
      tbody.appendChild(el("tr", {}, [el("td", { colspan: "7" }, [el("div", { class: "empty" }, "No transactions yet.")])]));
      return;
    }
    txns.forEach(t => {
      tbody.appendChild(el("tr", {}, [
        el("td", {}, el("span", { class: "num", style: "font-family:var(--font-mono);font-size:12.5px" }, shortId(t.transaction_id))),
        el("td", {}, t.transaction_type),
        el("td", {}, el("span", { class: "num" }, `\u20a6${formatNaira(t.amount).whole}`)),
        el("td", {}, t.payment_method || "\u2014"),
        el("td", {}, el("span", { class: `badge ${t.gateway === "Paystack" ? "badge-accent" : "badge-neutral"}` }, t.gateway || "\u2014")),
        el("td", {}, el("span", { class: `badge ${t.status === "success" ? "badge-success" : "badge-danger"}` }, t.status)),
        el("td", {}, formatDate(t.created_at)),
      ]));
    });
  }).catch(err => toast(err.message, "error"));
}
