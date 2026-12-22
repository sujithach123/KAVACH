"use strict";
const app = document.getElementById("app"),
  signout = document.getElementById("signout"),
  feedback = document.getElementById("feedback");
let user = null,
  csrf = "",
  challenge = null,
  contact = "",
  channel = "email",
  selected = null,
  orgs = [],
  timeout,
  authMode = "login";
let locale = "en";
try {
  const l = localStorage.getItem("kavach-language");
  if (KAVACH_DICT[l]) locale = l;
} catch {}
const tr = (key) => kavachTranslate(locale, key);
const ft = (key) =>
  user?.role === "farmer" ? tr(key) : kavachTranslate("en", key);
function setLocale(l) {
  if (!KAVACH_DICT[l]) return;
  locale = l;
  try {
    localStorage.setItem("kavach-language", l);
  } catch {}
  if (document.documentElement) {
    document.documentElement.lang = !user || user.role === "farmer" ? l : "en";
    document.documentElement.dir =
      (!user || user.role === "farmer") && KAVACH_RTL.has(l) ? "rtl" : "ltr";
  }
  signout.textContent =
    user?.role === "farmer" ? tr("signout") : kavachTranslate("en", "signout");
}
function languageOptions(selected = locale) {
  return KAVACH_LANGUAGES.map(
    ([id, name]) =>
      '<option value="' +
      id +
      '" ' +
      (id === selected ? "selected" : "") +
      ">" +
      esc(name + (id === "en" ? "" : " (Beta)")) +
      "</option>",
  ).join("");
}
function languagePicker() {
  return (
    '<div class="language-control"><label for="ui-language">' +
    esc(tr("language")) +
    '</label><select id="ui-language" aria-label="' +
    esc(tr("language")) +
    '">' +
    languageOptions() +
    "</select></div>"
  );
}
const partialNotice = () =>
  locale !== "en"
    ? '<p class="locale-note" lang="en">Beta translation: some instructions, programme content and messages remain in English. Native-language review is pending.</p>'
    : "";
const useSession = (r) => {
  user = r.user;
  csrf = r.csrf_token;
  challenge = null;
  setLocale(user.language || locale);
};

const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (v) => Number(v).toLocaleString("en-IN");
const today = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
function notify(message) {
  feedback.textContent = message;
  feedback.classList.add("visible");
  clearTimeout(timeout);
  timeout = setTimeout(() => feedback.classList.remove("visible"), 6000);
}
async function api(path, method = "GET", data) {
  const opts = {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
  };
  if (csrf) opts.headers["X-CSRF-Token"] = csrf;
  if (data !== undefined) opts.body = JSON.stringify(data);
  let r;
  try {
    r = await fetch(path.startsWith("/api/") ? path : "/api/v1" + path, opts);
  } catch {
    throw new Error(
      "Cannot reach KAVACH. Check your connection and try again.",
    );
  }
  let j;
  try {
    j = await r.json();
  } catch {
    throw new Error("The server returned an unexpected response. Try again.");
  }
  if (!r.ok) {
    if (r.status === 401 && user) {
      ++viewToken;
      user = null;
      csrf = "";
      authMode = "login";
      challenge = null;
      renderLogin();
    }
    throw new Error(
      typeof j.detail === "string"
        ? j.detail
        : Array.isArray(j.detail)
          ? j.detail.map((e) => e.msg).join("; ")
          : "Request failed (" + r.status + ")",
    );
  }
  return j;
}
function field(id, label, type = "text", value = "", more = "") {
  return (
    '<div class="field"><label for="' +
    id +
    '">' +
    label +
    '</label><input id="' +
    id +
    '" name="' +
    id +
    '" type="' +
    type +
    '" value="' +
    esc(value) +
    '" ' +
    more +
    " required></div>"
  );
}
function choice(id, label, items) {
  return (
    '<div class="field"><label for="' +
    id +
    '">' +
    label +
    '</label><select id="' +
    id +
    '" name="' +
    id +
    '">' +
    items
      .map(
        ([value, label]) =>
          '<option value="' + esc(value) + '">' + esc(label) + "</option>",
      )
      .join("") +
    "</select></div>"
  );
}
function btn(label, act, more = "") {
  return (
    '<button type="button" class="' +
    (more.includes("data-primary") ? "primary" : "") +
    '" data-action="' +
    act +
    '" ' +
    more +
    ">" +
    esc(label) +
    "</button>"
  );
}
function panel(title, body) {
  return '<section class="panel"><h2>' + title + "</h2>" + body + "</section>";
}
function table(headers, rows) {
  return (
    '<div class="scroll" tabindex="0" role="region" aria-label="Scrollable results"><table class="table"><thead><tr>' +
    headers.map((h) => '<th scope="col">' + h + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r) => "<tr>" + r.map((c) => "<td>" + c + "</td>").join("") + "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
const formData = (f) => Object.fromEntries(new FormData(f).entries());
function passwordField(id, label, autocomplete, minimum = "") {
  return (
    '<div class="field"><label for="' +
    id +
    '">' +
    esc(label) +
    '</label><div class="password-control"><input id="' +
    id +
    '" name="' +
    id +
    '" type="password" autocomplete="' +
    autocomplete +
    '" maxlength="128" ' +
    minimum +
    ' required><button type="button" class="password-toggle" data-password="' +
    id +
    '" aria-label="Show password" aria-pressed="false">Show</button></div></div>'
  );
}
function renderLogin() {
  setLocale(locale);
  signout.hidden = true;
  const mode = authMode,
    creating = mode === "register",
    resetting = mode === "reset",
    passwordMode = mode === "login";
  const heading = challenge
    ? tr("verify")
    : creating
      ? tr("register")
      : resetting
        ? tr("reset")
        : passwordMode
          ? tr("login")
          : tr("loginotp");
  const contactForm =
    choice("channel", "Contact method", [
      ["email", "Email"],
      ["sms", "Mobile SMS"],
    ]).replace(
      '<option value="' + channel + '">',
      '<option value="' + channel + '" selected>',
    ) +
    field(
      "contact",
      tr("contact"),
      "text",
      contact,
      'autocomplete="username" placeholder="Email or +91 mobile"',
    );
  const passwordFields =
    passwordField(
      "password",
      tr("password"),
      "new-password",
      'minlength="12"',
    ) +
    passwordField(
      "confirm_password",
      tr("confirmPassword"),
      "new-password",
      'minlength="12"',
    ) +
    '<p class="muted">Use at least 12 characters. A longer passphrase is recommended.</p>';
  const form = challenge
    ? '<form id="verify-form">' +
      field(
        "code",
        tr("otp"),
        "text",
        "",
        'inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6"',
      ) +
      (creating || resetting ? passwordFields : "") +
      '<button class="primary auth-submit">' +
      esc(creating ? tr("register") : resetting ? tr("reset") : tr("verify")) +
      "</button></form>" +
      group(
        btn("Request a new code", "resend"),
        btn("Change contact", "change-contact"),
      )
    : passwordMode
      ? '<form id="password-form">' +
        contactForm +
        passwordField("password", tr("password"), "current-password") +
        '<button class="primary auth-submit">' +
        esc(tr("login")) +
        '</button></form><div class="auth-links">' +
        btn(tr("reset"), "mode-reset") +
        btn(tr("loginotp"), "mode-otp") +
        "</div>"
      : '<form id="otp-form">' +
        contactForm +
        '<button class="primary auth-submit">' +
        esc(tr("send")) +
        '</button></form><div class="auth-links">' +
        btn(tr("login"), "mode-login") +
        "</div>";
  app.innerHTML =
    '<div class="auth-language">' +
    languagePicker() +
    '</div><div class="login national-login"><aside class="login-aside" lang="en"><h1>Seed access for an Andhra Pradesh pilot.</h1><p>A workspace for farmers and seed distribution teams. Pilot preparation; not a live public service.</p><div class="access-guide"><div><strong>Farmer access</strong><span>Request available seed and track your booking.</span></div><div><strong>Programme staff</strong><span>Use your provisioned account to manage verified supply and collection.</span></div><div><strong>Programme partners</strong><span>View programme outcomes and approved funding.</span></div></div></aside><section class="panel login-panel"><nav class="auth-tabs" aria-label="Account access">' +
    btn(
      tr("login"),
      "mode-login",
      !creating && !resetting ? 'aria-current="page"' : "",
    ) +
    btn(
      tr("register"),
      "mode-register",
      creating ? 'aria-current="page"' : "",
    ) +
    "</nav><h2>" +
    esc(heading) +
    '</h2><p class="muted intro">' +
    (challenge
      ? "Enter the six-digit code sent to " + esc(contact) + "."
      : creating
        ? "Create a farmer account with a verified email or mobile number."
        : resetting
          ? "Verify your registered contact to set a new password."
          : passwordMode
            ? "Use your verified contact and password. Staff and OTP-only accounts can sign in with a code."
            : "Use your verified contact to sign in. Staff access is provisioned separately.") +
    '</p><div id="auth-error" class="inline-error" role="alert" hidden></div>' +
    form +
    '<p class="locale-note" lang="en">One contact identifies one account. Anyone with access to a shared phone can reset its password. If farmers share a phone, ask the programme operator to book separately for each farmer.</p>' +
    partialNotice() +
    '<div class="auth-foot"><a href="/prototype">Research simulation</a></div></section></div>';
}
async function sendOTP(c, ct) {
  const r = await api("/auth/otp/start", "POST", { channel: c, contact: ct });
  channel = c;
  contact = ct;
  challenge = r.challenge_id;
  renderLogin();
  notify("Verification requested. Check your configured delivery channel.");
}
const v2 = (path, method = "GET", data) => api("/api/v2" + path, method, data);
let programmes = [],
  tab = "overview",
  roles = [],
  current = null,
  viewToken = 0;
const has = (...r) =>
  user?.role === "admin" || roles.some((x) => r.includes(x));
const ppath = () => "/programmes/" + current.id;
const get = (path) => v2(ppath() + path);
const post = (path, body = {}) => v2(ppath() + path, "POST", body);
const short = (x) => esc(String(x ?? "").slice(0, 8));
const money = (x) => "₹" + fmt((x || 0) / 100);
const state = (x) => {
  const k = String(x ?? "");
  const kind = [
    "active",
    "confirmed",
    "collected",
    "ready_for_pickup",
    "eligible",
    "received",
    "published",
    "approved",
    "completed",
    "released",
  ].includes(k)
    ? "positive"
    : [
          "cancelled",
          "ineligible",
          "rejected",
          "revoked",
          "damaged",
          "closed",
        ].includes(k)
      ? "negative"
      : [
            "pending",
            "review_pending",
            "proposed",
            "waitlisted",
            "partially_collected",
            "draft",
            "delayed",
          ].includes(k)
        ? "pending"
        : "neutral";
  return '<span class="state state-' + kind + '">' + human(k) + "</span>";
};
const human = (x) =>
  esc(
    user?.role === "farmer" && KAVACH_DICT.en[x]
      ? tr(x)
      : String(x ?? "").replaceAll("_", " "),
  );
const eventKey = () => crypto.randomUUID();
const empty = (message) => '<p class="empty">' + esc(message) + "</p>";
const options = (rows, label) => rows.map((x) => [x.id, label(x)]);
const textf = (id, label, value = "", required = true) =>
  field(id, label, "text", value, required ? "" : "data-optional").replace(
    required ? "__never__" : " required",
    "",
  );
const num = (id, label, value = 1, min = 1) =>
  field(id, label, "number", value, 'min="' + min + '" step="1"');
const datef = (id, label, value = today()) => field(id, label, "date", value);
const sel = (id, label, rows) => choice(id, label, rows);
const bool = (id, label) =>
  '<label class="check"><input type="checkbox" name="' +
  id +
  '"> ' +
  esc(label) +
  "</label>";
const optional = (id, label) =>
  field(id, label, "text", "", "").replace(" required", "");
const reason = () => textf("reason", "Reason");
const renderRows = (heads, rows, message = "No records yet.") =>
  rows.length ? table(heads, rows) : empty(message);
const values = (f) => Object.fromEntries(new FormData(f).entries());
const cash = (x) => Math.round(Number(x) * 100);
const metric = (pairs) =>
  '<div class="metrics">' +
  pairs
    .map(
      ([label, n]) =>
        '<div class="metric"><small>' +
        esc(label) +
        "</small><strong>" +
        esc(n) +
        "</strong></div>",
    )
    .join("") +
  "</div>";
let actions = new Map(),
  seq = 0;
function action(label, fn, primary = false) {
  const id = "a" + ++seq;
  actions.set(id, fn);
  return (
    '<button type="button" class="' +
    (primary ? "primary" : "") +
    '" data-op="' +
    id +
    '">' +
    esc(label) +
    "</button>"
  );
}
const group = (...html) =>
  '<div class="actions">' + html.filter(Boolean).join("") + "</div>";
function formModal(title, body, handler, submit = "Save") {
  const d = document.createElement("dialog");
  d.setAttribute("aria-label", title);
  d.innerHTML =
    "<h2>" +
    esc(title) +
    '</h2><form><div class="modal-fields">' +
    body +
    '</div><p class="form-error" role="alert"></p><div class="actions"><button class="primary">' +
    esc(submit) +
    '</button><button type="button" data-close>' +
    esc(ft("cancel")) +
    "</button></div></form>";
  document.body.append(d);
  d.querySelector("[data-close]").onclick = () => d.close();
  d.addEventListener("close", () => d.remove());
  d.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    let b = e.submitter;
    b.disabled = true;
    const err = d.querySelector(".form-error");
    err.textContent = "";
    try {
      await handler(values(e.target));
      d.close();
      notify("Saved.");
      await dashboard();
    } catch (ex) {
      err.textContent = ex.message;
      b.disabled = false;
    }
  };
  d.showModal();
}
function ask(title, body, handler, submit) {
  return () => formModal(title, body, handler, submit);
}
function confirmReason(title, path) {
  return ask(title, reason(), (v) => post(path, v), "Confirm");
}
function reportPanel(r) {
  if (r.suppressed) return panel("Programme outcomes", empty(r.reason));
  return (
    metric([
      ["Eligible demand", fmt(r.eligible_demand)],
      ["Reserved packs", fmt(r.reserved_outstanding)],
      ["Net collected", fmt(r.net_collected)],
      ["Actual expenditure", money(r.actual_expense_paise)],
    ]) +
    panel(
      "Distribution outcomes",
      renderRows(
        ["Measure", "Quantity"],
        Object.entries(r)
          .filter(([k]) => k !== "actual_expense_paise")
          .map(([k, v]) => [human(k), fmt(v)]),
      ),
    )
  );
}
function bookingFields(sites, staff = false, supervisor = false) {
  const tl = (k) => (staff ? kavachTranslate("en", k) : tr(k));
  return (
    sel(
      "site_id",
      tl("pickup"),
      options(sites, (x) => x.name + " — " + x.location),
    ) +
    textf("area", tl("area")) +
    num("packs", tl("packs")) +
    sel(
      "barrier",
      tl("assistance"),
      [
        "None",
        "Booking route",
        "Affordability",
        "Eligibility clarification",
        "Pickup timing",
        "Other",
      ].map((x) => [x, tl(x === "None" ? "none" : x)]),
    ) +
    '<div class="field"><label for="language">' +
    esc(tl("language")) +
    '</label><select id="language" name="language">' +
    languageOptions(staff ? "en" : locale) +
    "</select></div>" +
    sel("contact_preference", tl("updates"), [
      ["account_updates", tl("account_updates")],
      ["in_person", tl("in_person")],
      ["no_contact", tl("no_contact")],
    ]) +
    (staff
      ? textf("participant_ref", "Non-sensitive participant reference")
      : "") +
    (supervisor
      ? bool("existing_commitment", "Verified existing protected commitment")
      : "")
  );
}
const bookingBody = (v) => ({
  ...v,
  packs: +v.packs,
  existing_commitment: v.existing_commitment === "on",
});
function pickupDetails(b) {
  return (
    (b.pickup_reservations || [])
      .map(
        (r) =>
          '<div class="subrow">' +
          esc(r.site_name) +
          " · " +
          esc(r.day) +
          " " +
          esc(r.start_time.slice(0, 5)) +
          "–" +
          esc(r.end_time.slice(0, 5)) +
          " · " +
          (r.qty - r.issued - r.released) +
          " outstanding " +
          (has("supervisor") && r.qty > r.issued + r.released
            ? action("Release", () => {
                const k = eventKey();
                formModal(
                  "Release reservation",
                  num("qty", "Packs", r.qty - r.issued - r.released) + reason(),
                  (v) =>
                    post("/reservations/" + r.id + "/release", {
                      ...v,
                      qty: +v.qty,
                      event_key: k,
                    }),
                );
              })
            : "") +
          "</div>",
      )
      .join("") || "—"
  );
}
async function farmerPage() {
  const [offers, mine] = await Promise.all([
    current ? get("/offers") : [],
    v2("/bookings/mine"),
  ]);
  if (tab === "bookings")
    return panel(
      esc(tr("requests")),
      renderRows(
        ["reference", "requested", "status", "collected", "pickup"].map((k) =>
          esc(tr(k)),
        ),
        mine.map((b) => [
          short(b.id),
          b.packs,
          state(b.status),
          b.net_collected,
          pickupDetails(b) +
            group(
              action(tr("updates"), async () => {
                const x = await v2(
                  "/programmes/" +
                    b.programme_id +
                    "/bookings/" +
                    b.id +
                    "/updates",
                );
                showDetails(
                  tr("updates"),
                  x
                    .map((a) => human(a.kind) + " — " + esc(a.message))
                    .join("<br>"),
                );
              }),
            ),
        ]),
      ),
    );
  return (
    '<div class="offer-grid">' +
    offers
      .map((o) =>
        panel(
          esc(o.crop) + " · " + esc(o.variety),
          '<div class="offer-price">' +
            money(o.price_paise) +
            " <small>/ " +
            o.pack_kg +
            ' kg</small></div><div class="offer-info">' +
            [
              ["bookingdeadline", o.booking_cutoff],
              ["deliverydeadline", o.delivery_cutoff],
              ["eligibility", o.eligibility],
              ["proof", o.proof],
              ["channels", o.channels],
              ["shortage", o.shortage_terms],
            ]
              .map(
                ([k, v]) =>
                  "<div><span>" + esc(tr(k)) + "</span>" + esc(v) + "</div>",
              )
              .join("") +
            '</div><p class="notice" lang="en">A request is not a confirmed reservation. Only one self-booking per account per offer. Farmers sharing a phone should request operator-assisted booking.</p>' +
            group(
              action(
                tr("request"),
                ask(
                  tr("request"),
                  bookingFields(o.sites),
                  (v) => post("/offers/" + o.id + "/bookings", bookingBody(v)),
                  tr("submit"),
                ),
                true,
              ),
            ),
        ),
      )
      .join("") +
    "</div>" +
    (offers.length ? "" : empty(tr("nooffers")))
  );
}
function showDetails(title, html) {
  const d = document.createElement("dialog");
  d.setAttribute("aria-label", title);
  d.innerHTML =
    "<h2>" +
    esc(title) +
    '</h2><div class="detail-body">' +
    html +
    '</div><button type="button" data-close>Close</button>';
  document.body.append(d);
  d.querySelector("button").onclick = () => d.close();
  d.addEventListener("close", () => d.remove());
  d.showModal();
}
function offerFields(sites, o = {}) {
  return (
    textf("crop", "Crop", o.crop) +
    textf("variety", "Variety", o.variety) +
    num("pack_kg", "Pack weight (kg)", o.pack_kg || 10) +
    field(
      "price",
      "Per-pack price (₹)",
      "number",
      (o.price_paise || 0) / 100,
      'step="0.01" min="0"',
    ) +
    textf("eligibility", "Eligibility policy", o.eligibility) +
    textf("proof", "Accepted proof", o.proof) +
    textf("channels", "Booking channels", o.channels) +
    textf("shortage_terms", "Shortage terms", o.shortage_terms) +
    datef("booking_cutoff", "Booking cutoff", o.booking_cutoff || today()) +
    datef("delivery_cutoff", "Delivery cutoff", o.delivery_cutoff || today()) +
    "<fieldset><legend>Pickup locations</legend>" +
    sites
      .map(
        (s) =>
          '<label class="check"><input type="checkbox" name="site_' +
          esc(s.id) +
          '" ' +
          (o.sites?.some((x) => x.id === s.id) ? "checked" : "") +
          "> " +
          esc(s.name) +
          "</label>",
      )
      .join("") +
    "</fieldset>"
  );
}
function offerBody(v, prior) {
  const site_ids = Object.keys(v)
    .filter((k) => k.startsWith("site_"))
    .map((k) => k.slice(5));
  return {
    family_id: prior?.family_id || null,
    crop: v.crop,
    variety: v.variety,
    pack_kg: +v.pack_kg,
    price_paise: cash(v.price),
    eligibility: v.eligibility,
    proof: v.proof,
    channels: v.channels,
    shortage_terms: v.shortage_terms,
    booking_cutoff: v.booking_cutoff,
    delivery_cutoff: v.delivery_cutoff,
    site_ids,
  };
}
async function offersPage() {
  const [offers, sites] = await Promise.all([get("/offers"), get("/sites")]);
  return (
    panel(
      "Offer catalogue",
      has("supervisor") && sites.length
        ? group(
            action(
              "Create offer",
              ask(
                "New offer",
                offerFields(sites),
                (v) => post("/offers", offerBody(v)),
                "Create draft",
              ),
              true,
            ),
          )
        : "",
    ) +
    renderRows(
      ["Crop / version", "Price", "Deadline", "Status", "Actions"],
      offers.map((o) => [
        esc(o.crop + " · " + o.variety) + " / v" + o.version,
        money(o.price_paise),
        esc(o.delivery_cutoff),
        state(o.state),
        group(
          has("supervisor") &&
            o.state === "draft" &&
            action("Publish", async () => {
              await post("/offers/" + o.id + "/publish");
              await dashboard();
            }),
          has("supervisor") &&
            o.state === "published" &&
            action("Close", async () => {
              await post("/offers/" + o.id + "/close");
              await dashboard();
            }),
          has("supervisor") &&
            action(
              "New version",
              ask("Revise offer terms", offerFields(sites, o), (v) =>
                post("/offers", offerBody(v, o)),
              ),
            ),
          has("supervisor", "intake") &&
            o.state === "published" &&
            action(
              "Assisted booking",
              ask(
                "Assisted booking",
                bookingFields(o.sites, true, has("supervisor")),
                (v) => post("/offers/" + o.id + "/bookings", bookingBody(v)),
              ),
            ),
        ),
      ]),
    )
  );
}
async function sitesPage() {
  const [sites, slots] = await Promise.all([get("/sites"), get("/slots")]);
  return (
    panel(
      "Pickup locations",
      group(
        has("supervisor") &&
          action(
            "Add site",
            ask(
              "New location",
              textf("name", "Site name") +
                textf("location", "Address / location"),
              (v) => post("/sites", v),
            ),
            true,
          ),
      ) +
        renderRows(
          ["Name", "Location", "Status"],
          sites.map((s) => [
            esc(s.name),
            esc(s.location),
            s.active ? "Active" : "Inactive",
          ]),
        ),
    ) +
    panel(
      "Pickup slots",
      group(
        has("supervisor") &&
          sites.length &&
          action(
            "Add slot",
            ask(
              "New pickup slot",
              sel(
                "site_id",
                "Location",
                options(sites, (x) => x.name),
              ) +
                datef("day", "Date") +
                field("start_time", "Start time", "time", "09:00") +
                field("end_time", "End time", "time", "12:00") +
                num("capacity", "Maximum packs"),
              (v) => post("/slots", { ...v, capacity: +v.capacity }),
            ),
            true,
          ),
      ) +
        renderRows(
          ["Site", "Date", "Time", "Free capacity", "Status", "Action"],
          slots.map((s) => [
            esc(sites.find((x) => x.id === s.site_id)?.name || s.site_id),
            esc(s.day),
            esc(s.start_time + "–" + s.end_time),
            s.capacity_remaining,
            human(s.status),
            has("supervisor") && s.status === "open"
              ? action(
                  "Close",
                  confirmReason("Close slot", "/slots/" + s.id + "/close"),
                )
              : "—",
          ]),
        ),
    )
  );
}
async function bookingsPage() {
  const bookings = await get("/bookings");
  let lots = [],
    slots = [],
    decisions = [],
    commitments = [];
  if (has("supervisor"))
    [lots, slots, decisions, commitments] = await Promise.all([
      get("/stock"),
      get("/slots"),
      get("/decisions"),
      get("/commitments"),
    ]);
  return panel(
    "Booking & eligibility queue",
    renderRows(
      [
        "Reference / area",
        "Requested",
        "Status",
        "Outstanding",
        "Net collected",
        "Actions",
      ],
      bookings.map((b) => [
        short(b.id) + " · " + esc(b.area),
        b.packs,
        human(b.status),
        b.outstanding,
        b.net_collected,
        group(
          has("supervisor", "reviewer") &&
            !b.cancelled &&
            !b.reserved &&
            b.source !== "existing" &&
            action(
              "Review",
              ask(
                "Eligibility review",
                sel("decision", "Decision", [
                  ["eligible|approved_policy", "Eligible — approved policy"],
                  [
                    "pending|insufficient_evidence",
                    "Pending — evidence needed",
                  ],
                  ["pending|clarification_required", "Pending — clarification"],
                  ["ineligible|outside_policy", "Ineligible — outside policy"],
                ]),
                (v) => {
                  let [status, reason_code] = v.decision.split("|");
                  return post("/bookings/" + b.id + "/review", {
                    status,
                    reason_code,
                  });
                },
              ),
            ),
          has("supervisor") &&
            b.review_status === "eligible" &&
            !b.cancelled &&
            b.unreserved > 0 &&
            action(
              "Reserve",
              () => {
                const eligibleLots = lots.filter(
                  (l) =>
                    l.site_id === b.site_id &&
                    l.free > 0 &&
                    commitments.find((c) => c.id === l.commitment_id)
                      ?.offer_id === b.offer_id,
                );
                const validSlots = slots.filter(
                  (s) =>
                    s.site_id === b.site_id &&
                    s.capacity_remaining > 0 &&
                    s.status === "open",
                );
                const validDecisions = decisions.filter(
                  (d) => d.active && d.offer_id === b.offer_id,
                );
                if (
                  !eligibleLots.length ||
                  !validSlots.length ||
                  (!validDecisions.length && b.source !== "existing")
                )
                  throw Error(
                    "Verified stock, available slot and approved plan are required.",
                  );
                const k = eventKey();
                formModal(
                  "Reserve packs",
                  sel(
                    "lot_id",
                    "Verified lot",
                    options(
                      eligibleLots,
                      (l) => l.lot_ref + " — " + l.free + " free",
                    ),
                  ) +
                    sel(
                      "slot_id",
                      "Pickup slot",
                      options(
                        validSlots,
                        (s) =>
                          s.day +
                          " " +
                          s.start_time +
                          " — " +
                          s.capacity_remaining +
                          " free",
                      ),
                    ) +
                    (b.source === "existing"
                      ? ""
                      : sel(
                          "decision_id",
                          "Active decision",
                          options(
                            validDecisions,
                            (d) =>
                              d.route +
                              " — " +
                              (d.ceiling - d.used) +
                              " remaining",
                          ),
                        )) +
                    num("qty", "Packs", b.unreserved) +
                    bool("consent", "Participant agreed to reservation"),
                  (v) =>
                    post("/bookings/" + b.id + "/reservations", {
                      ...v,
                      qty: +v.qty,
                      consent: v.consent === "on",
                      event_key: k,
                      decision_id: v.decision_id || null,
                    }),
                );
              },
              true,
            ),
          has("supervisor") &&
            !b.cancelled &&
            action(
              "Cancel",
              confirmReason(
                "Cancel uncollected booking",
                "/bookings/" + b.id + "/cancel",
              ),
            ),
          action("Pickup details", () =>
            showDetails("Pickup details", pickupDetails(b)),
          ),
        ),
      ]),
    ),
  );
}
async function inventoryPage() {
  const [offers, sites, stock, commitments, funding, recs] = await Promise.all([
    get("/offers"),
    get("/sites"),
    get("/stock"),
    get("/commitments"),
    get("/funding"),
    get("/reconciliations"),
  ]);
  const offerOptions = options(offers, (o) => o.crop + " / v" + o.version),
    siteOptions = options(sites, (s) => s.name),
    fundOptions = [
      ["", "Ordinary (no funding)"],
      ...options(funding, (f) => f.sponsor_ref + " · " + f.status),
    ];
  const makeCommit = () =>
    formModal(
      "Supplier commitment",
      sel("offer_id", "Offer", offerOptions) +
        textf("supplier_ref", "Supplier reference") +
        sel("route", "Stock route", [
          ["ordinary", "Ordinary"],
          ["sponsored", "Sponsored"],
        ]) +
        sel("funding_id", "Funding allocation", fundOptions) +
        num("qty", "Committed packs") +
        field("cost", "Cost per pack (₹)", "number", 0, 'min="0" step="0.01"') +
        datef("promised_date", "Promised delivery"),
      (v) =>
        post("/offers/" + v.offer_id + "/commitments", {
          supplier_ref: v.supplier_ref,
          route: v.route,
          funding_id: v.funding_id || null,
          qty: +v.qty,
          unit_cost_paise: cash(v.cost),
          promised_date: v.promised_date,
        }),
    );
  return (
    panel(
      "Funding allocations",
      group(
        has("supervisor") &&
          offers.length &&
          action(
            "Propose funding",
            ask(
              "Funding allocation",
              sel("offer_id", "Offer", offerOptions) +
                textf("sponsor_ref", "Sponsor reference") +
                num("ceiling_packs", "Maximum packs") +
                field(
                  "budget",
                  "Maximum budget (₹)",
                  "number",
                  100,
                  'min="0.01" step="0.01"',
                ),
              (v) =>
                post("/offers/" + v.offer_id + "/funding", {
                  sponsor_ref: v.sponsor_ref,
                  ceiling_packs: +v.ceiling_packs,
                  ceiling_paise: cash(v.budget),
                }),
            ),
            true,
          ),
      ) +
        renderRows(
          ["Sponsor", "Packs", "Budget", "Status", "Action"],
          funding.map((f) => [
            esc(f.sponsor_ref),
            f.ceiling_packs,
            money(f.ceiling_paise),
            state(f.status),
            has("supervisor") && f.status === "proposed"
              ? action(
                  "Approve",
                  confirmReason(
                    "Approve funding",
                    "/funding/" + f.id + "/approve",
                  ),
                )
              : "—",
          ]),
        ),
    ) +
    panel(
      "Supplier commitments",
      group(offers.length && action("Add commitment", makeCommit, true)) +
        renderRows(
          [
            "Supplier",
            "Route",
            "Promised packs",
            "Promised date",
            "Status",
            "Actions",
          ],
          commitments.map((c) => [
            esc(c.supplier_ref),
            human(c.route),
            c.qty,
            esc(c.promised_date),
            state(c.status),
            group(
              has("supervisor") &&
                c.status === "proposed" &&
                action(
                  "Confirm",
                  confirmReason(
                    "Confirm supplier commitment",
                    "/commitments/" + c.id + "/confirm",
                  ),
                ),
              c.status === "confirmed" &&
                action("Record receipt", () => {
                  const k = eventKey();
                  formModal(
                    "Verified physical receipt",
                    sel("site_id", "Delivery site", siteOptions) +
                      textf("lot_ref", "Lot reference") +
                      num("qty", "Received packs") +
                      datef("received_date", "Received date") +
                      bool("verified", "I verified the physical delivery"),
                    (v) =>
                      post("/commitments/" + c.id + "/receipts", {
                        ...v,
                        qty: +v.qty,
                        verified: v.verified === "on",
                        event_key: k,
                      }),
                  );
                }),
              c.status === "confirmed" &&
                action(
                  "Reschedule",
                  ask(
                    "New delivery date",
                    datef("promised_date", "Date") + reason(),
                    (v) => post("/commitments/" + c.id + "/delay", v),
                  ),
                ),
              has("supervisor") &&
                c.status !== "cancelled" &&
                action(
                  "Cancel",
                  confirmReason(
                    "Cancel commitment",
                    "/commitments/" + c.id + "/cancel",
                  ),
                ),
            ),
          ]),
        ),
    ) +
    panel(
      "Physical stock ledger",
      renderRows(
        ["Lot", "Location", "On hand", "Reserved", "Free", "Actions"],
        stock.map((l) => [
          esc(l.lot_ref),
          esc(sites.find((s) => s.id === l.site_id)?.name || l.site_id),
          l.on_hand,
          l.outstanding,
          l.free,
          group(
            action("Movements", async () => {
              const r = await get("/stock/" + l.id + "/movements");
              showDetails(
                "Stock ledger",
                renderRows(
                  ["Movement", "Quantity", "Reason"],
                  r.map((x) => [human(x.kind), x.qty, esc(x.reason)]),
                ),
              );
            }),
            l.free > 0 &&
              action("Transfer", () => {
                const k = eventKey();
                formModal(
                  "Move free stock",
                  sel(
                    "site_id",
                    "Destination",
                    siteOptions.filter((x) => x[0] !== l.site_id),
                  ) +
                    num("qty", "Packs") +
                    reason(),
                  (v) =>
                    post("/stock/" + l.id + "/transfer", {
                      ...v,
                      qty: +v.qty,
                      event_key: k,
                    }),
                );
              }),
            l.free > 0 &&
              action("Damage", () => {
                const k = eventKey();
                formModal(
                  "Record damage",
                  num("qty", "Packs") + reason(),
                  (v) =>
                    post("/stock/" + l.id + "/damage", {
                      ...v,
                      qty: +v.qty,
                      event_key: k,
                    }),
                );
              }),
            action(
              "Count",
              ask(
                "Physical count",
                num("counted", "Counted packs", l.on_hand, 0) +
                  textf("note", "Count note"),
                (v) =>
                  post("/stock/" + l.id + "/counts", {
                    ...v,
                    counted: +v.counted,
                  }),
              ),
            ),
          ),
        ]),
      ),
    ) +
    panel(
      "Reconciliation",
      renderRows(
        ["Lot", "Expected", "Counted", "Discrepancy", "Status", "Action"],
        recs.map((r) => [
          short(r.lot_id),
          r.expected,
          r.counted,
          r.discrepancy,
          human(r.status),
          has("supervisor") && r.status === "open"
            ? action(
                "Resolve",
                ask(
                  "Resolve discrepancy",
                  num("counted", "Verified recount", r.counted, 0) +
                    textf("note", "Resolution note"),
                  (v) =>
                    post("/reconciliations/" + r.id + "/resolve", {
                      ...v,
                      counted: +v.counted,
                    }),
                ),
              )
            : "—",
        ]),
      ),
    )
  );
}
async function plansPage() {
  const offers = await get("/offers");
  const plans = await Promise.all(
    offers.map((o) => get("/offers/" + o.id + "/plan")),
  );
  const decisions = has("supervisor") ? await get("/decisions") : [];
  return (
    offers
      .map((o, i) => {
        const p = plans[i];
        return panel(
          esc(o.crop) + " · v" + o.version,
          metric([
            ["New demand", fmt(p.eligible_unreserved_new)],
            ["Ordinary feasible", fmt(p.ordinary_feasible)],
            ["Combined feasible", fmt(p.combined_feasible)],
            ["Protected waiting", fmt(p.protected_waiting)],
          ]) +
            renderRows(
              [
                "Site reference",
                "Ordinary free",
                "Sponsored free",
                "Capacity",
                "Protected waiting",
              ],
              p.sites.map((s) => [
                short(s.site_id),
                s.ordinary_free,
                s.sponsored_free,
                s.capacity,
                s.protected_waiting,
              ]),
            ) +
            '<div class="notice">Expected deliveries are not available inventory. Approval applies to the current verified plan only.</div>' +
            group(
              has("supervisor") &&
                o.state !== "draft" &&
                (p.ordinary_feasible || p.combined_feasible) &&
                action(
                  "Review & approve plan",
                  ask(
                    "Approve verified plan",
                    sel("route", "Allocation route", [
                      ...(p.ordinary_feasible
                        ? [["ordinary", "Ordinary · " + p.ordinary_feasible]]
                        : []),
                      ...(p.combined_feasible
                        ? [["combined", "Combined · " + p.combined_feasible]]
                        : []),
                    ]) + reason(),
                    async (v) => {
                      const snap = await post("/offers/" + o.id + "/snapshots");
                      await post("/snapshots/" + snap.id + "/approve", v);
                    },
                    "Approve",
                  ),
                  true,
                ),
            ),
        );
      })
      .join("") +
    panel(
      "Decision history",
      renderRows(
        ["Offer", "Route", "Ceiling", "Used", "Status"],
        decisions.map((d) => [
          short(d.offer_id),
          human(d.route),
          d.ceiling,
          d.used,
          d.active ? "Active" : "Superseded",
        ]),
      ),
    )
  );
}
async function pickupPage() {
  const allSites = await get("/sites");
  const sites = has("supervisor")
    ? allSites
    : allSites.filter((s) => current.my_pickup_sites?.includes(s.id));
  if (!sites.length) return empty("No pickup locations assigned.");
  const registers = await Promise.all(
    sites.map((s) => get("/sites/" + s.id + "/register")),
  );
  const issue = has("supervisor") ? await get("/issues") : [];
  return (
    panel(
      "Collection desk",
      '<p class="muted">Confirm physical handover only. Each operation uses a stable idempotency key.</p>' +
        group(
          action("Sync offline records", () =>
            formModal(
              "Sync offline register",
              '<div class="field"><label for="events">JSON array of handover records (include stable event_key)</label><textarea id="events" name="events" rows="9" required></textarea></div>',
              (v) => {
                let events = JSON.parse(v.events);
                if (!Array.isArray(events)) throw Error("Paste a JSON array.");
                return post("/offline-sync", { events });
              },
              "Sync verified records",
            ),
          ),
          has("supervisor") &&
            action(
              "Release expired reservations",
              confirmReason(
                "Release expired reservations after checking offline registers",
                "/reservations/expire",
              ),
            ),
        ),
    ) +
    sites
      .map((s, i) =>
        panel(
          esc(s.name),
          renderRows(
            ["Booking reference", "Day", "Outstanding", "Action"],
            registers[i].map((r) => [
              short(r.booking_id),
              esc(r.day),
              r.qty - r.issued - r.released,
              action(
                "Record pickup",
                () => {
                  const k = eventKey();
                  formModal(
                    "Confirm physical handover",
                    num(
                      "qty",
                      "Packs handed over",
                      r.qty - r.issued - r.released,
                    ) +
                      datef("occurred_day", "Actual day") +
                      bool(
                        "physically_handed_over",
                        "I confirm the physical handover",
                      ) +
                      (has("supervisor")
                        ? optional("late_reason", "Reason if late")
                        : ""),
                    (v) =>
                      post("/issues", {
                        reservation_id: r.reservation_id,
                        qty: +v.qty,
                        occurred_day: v.occurred_day,
                        physically_handed_over:
                          v.physically_handed_over === "on",
                        late_reason: v.late_reason || null,
                        event_key: k,
                      }),
                    "Record handover",
                  );
                },
                true,
              ),
            ]),
          ),
        ),
      )
      .join("") +
    (has("supervisor")
      ? panel(
          "Collection history",
          renderRows(
            ["Issue", "Booking", "Issued", "Returned", "Day", "Action"],
            issue.map((i) => [
              short(i.id),
              short(i.booking_id),
              i.qty,
              i.returned,
              esc(i.occurred_day),
              i.qty > i.returned
                ? action("Record return", () => {
                    const k = eventKey();
                    formModal(
                      "Return packs",
                      num("qty", "Packs", i.qty - i.returned) +
                        reason() +
                        bool("reusable", "Verified reusable stock"),
                      (v) =>
                        post("/issues/" + i.id + "/returns", {
                          ...v,
                          qty: +v.qty,
                          reusable: v.reusable === "on",
                          event_key: k,
                        }),
                    );
                  })
                : "—",
            ]),
          ),
        )
      : "")
  );
}
async function financePage() {
  const [funds, commits, expenses] = await Promise.all([
    get("/funding"),
    get("/commitments"),
    get("/expenses"),
  ]);
  return panel(
    "Expense register",
    group(
      action(
        "Record expense",
        () => {
          const k = eventKey();
          formModal(
            "Record actual expense",
            sel("category", "Expense category", [
              ["seed_purchase", "Seed purchase"],
              ["transport", "Transport"],
              ["pickup", "Pickup"],
              ["other", "Other"],
            ]) +
              sel("commitment_id", "Commitment (seed purchase only)", [
                ["", "No commitment"],
                ...options(commits, (c) => c.supplier_ref + " · " + c.status),
              ]) +
              sel("funding_id", "Funding allocation", [
                ["", "Ordinary"],
                ...options(funds, (f) => f.sponsor_ref),
              ]) +
              field(
                "amount",
                "Actual amount (₹)",
                "number",
                1,
                'min="0.01" step="0.01"',
              ) +
              textf("reference", "Invoice / reference"),
            (v) =>
              post("/expenses", {
                category: v.category,
                commitment_id: v.commitment_id || null,
                funding_id: v.funding_id || null,
                amount_paise: cash(v.amount),
                reference: v.reference,
                event_key: k,
              }),
          );
        },
        true,
      ),
    ) +
      renderRows(
        ["Reference", "Category", "Amount"],
        expenses.map((e) => [
          esc(e.reference),
          human(e.category),
          money(e.amount_paise),
        ]),
      ),
  );
}
async function outreachPage() {
  const [offers, rows] = await Promise.all([get("/offers"), get("/outreach")]);
  return panel(
    "Outreach checks",
    group(
      offers.length &&
        action(
          "Record outreach",
          ask(
            "Outreach check",
            sel(
              "offer_id",
              "Offer",
              options(offers, (o) => o.crop + " v" + o.version),
            ) +
              textf("area", "Area") +
              sel(
                "barrier",
                "Barrier",
                [
                  "Notice",
                  "Eligibility",
                  "Affordability",
                  "Pickup",
                  "Supply",
                ].map((x) => [x, x]),
              ) +
              sel(
                "evidence",
                "Evidence",
                ["confirmed", "possible", "unknown"].map((x) => [x, x]),
              ) +
              textf("action", "Action"),
            (v) => {
              const { offer_id, ...body } = v;
              return post("/offers/" + offer_id + "/outreach", body);
            },
          ),
          true,
        ),
    ) +
      renderRows(
        ["Area", "Barrier", "Evidence", "Action", "Status", ""],
        rows.map((r) => [
          esc(r.area),
          human(r.barrier),
          human(r.evidence),
          esc(r.action),
          human(r.status),
          r.status === "open"
            ? action(
                "Resolve",
                confirmReason(
                  "Resolve outreach",
                  "/outreach/" + r.id + "/resolve",
                ),
              )
            : "—",
        ]),
      ),
  );
}
async function staffPage() {
  const [staff, members, sites] = await Promise.all([
    get("/staff"),
    get("/memberships"),
    get("/sites"),
  ]);
  return panel(
    "Programme team",
    group(
      staff.length &&
        action(
          "Assign role",
          ask(
            "Programme membership",
            sel(
              "user_id",
              "Staff reference",
              options(staff, (s) => s.id + " · " + s.role),
            ) +
              sel(
                "role",
                "Role",
                [
                  "supervisor",
                  "reviewer",
                  "intake",
                  "inventory",
                  "pickup",
                  "reporter",
                ].map((r) => [r, r]),
              ) +
              sel("site_id", "Site (pickup role only)", [
                ["", "No site"],
                ...options(sites, (s) => s.name),
              ]),
            (v) => post("/memberships", { ...v, site_id: v.site_id || null }),
          ),
          true,
        ),
    ) +
      renderRows(
        ["Staff reference", "Role", "Site", "Status", "Action"],
        members.map((m) => [
          short(m.user_id),
          human(m.role),
          esc(sites.find((s) => s.id === m.site_id)?.name || "—"),
          m.active ? "Active" : "Revoked",
          m.active
            ? action("Revoke", async () => {
                if (confirm("Revoke this membership?")) {
                  await v2(ppath() + "/memberships/" + m.id, "DELETE");
                  await dashboard();
                }
              })
            : "—",
        ]),
      ),
  );
}
async function auditPage() {
  const r = await get("/audit");
  return panel(
    "Audit log",
    renderRows(
      ["Date", "Event", "Resource", "Actor"],
      r.map((a) => [
        esc(new Date(a.created_at * 1000).toLocaleString("en-IN")),
        human(a.event),
        short(a.resource_id),
        short(a.actor_id),
      ]),
    ),
  );
}
function adminPanel() {
  return panel(
    "Administration",
    group(
      action(
        "Create organization",
        ask("Create organization", textf("name", "Organization name"), (v) =>
          api("/organizations", "POST", v),
        ),
        true,
      ),
      orgs.length &&
        action(
          "Provision staff",
          ask(
            "Provision staff account",
            sel(
              "org_id",
              "Organization",
              options(orgs, (o) => o.name),
            ) +
              sel("role", "Account role", [
                ["operator", "Operator"],
                ["sponsor", "Sponsor"],
              ]) +
              sel("channel", "Verification channel", [
                ["email", "Email"],
                ["sms", "Mobile SMS"],
              ]) +
              textf("contact", "Email / mobile contact"),
            (v) => api("/staff", "POST", v),
          ),
        ),
      (user.role === "operator" || orgs.length) &&
        action(
          "Create programme",
          ask(
            "New programme",
            (user.role === "admin"
              ? sel(
                  "org_id",
                  "Organization",
                  options(orgs, (o) => o.name),
                )
              : "") +
              textf("name", "Programme name") +
              textf("season", "Season") +
              textf("geography", "Geography"),
            async (v) => {
              const org = v.org_id || user.org_id;
              delete v.org_id;
              const r = await v2(
                "/organizations/" + org + "/programmes",
                "POST",
                v,
              );
              selected = r.id;
              tab = "offers";
            },
          ),
          true,
        ),
    ),
  );
}
function tabList() {
  if (user.role === "farmer")
    return [
      ["overview", tr("seed")],
      ["bookings", tr("requests")],
    ];
  if (!current) return [["overview", "Overview"]];
  return [
    ["overview", "Overview"],
    ...(has("supervisor", "reviewer", "intake", "inventory")
      ? [["offers", "Offers"]]
      : []),
    ...(has("supervisor", "inventory", "intake", "pickup")
      ? [["sites", "Pickup sites"]]
      : []),
    ...(has("supervisor", "reviewer", "intake")
      ? [["bookings", "Bookings"]]
      : []),
    ...(has("supervisor", "inventory")
      ? [
          ["inventory", "Supply & stock"],
          ["plans", "Allocation plans"],
        ]
      : []),
    ...(has("supervisor", "pickup") ? [["pickup", "Collection"]] : []),
    ...(has("supervisor")
      ? [
          ["finance", "Expenses"],
          ["staff", "Team"],
          ["audit", "Audit log"],
        ]
      : []),
    ...(has("supervisor", "intake") ? [["outreach", "Outreach"]] : []),
  ];
}
async function dashboard() {
  const token = ++viewToken;
  if (!user) return renderLogin();
  signout.hidden = false;
  setLocale(locale);
  programmes = await v2("/programmes");
  if (user.role === "admin") orgs = await api("/organizations");
  else orgs = [];
  if (token !== viewToken) return;
  if (!programmes.some((p) => p.id === selected))
    selected = programmes[0]?.id || null;
  current = programmes.find((p) => p.id === selected) || null;
  roles = current?.my_roles || [];
  const tabs = tabList();
  if (!tabs.some((t) => t[0] === tab)) tab = "overview";
  actions.clear();
  seq = 0;
  const title =
    user.role === "farmer"
      ? tr("seed")
      : user.role === "sponsor"
        ? "Programme outcomes"
        : "Operations workspace";
  const navButtons = tabs
    .map(
      ([id, l]) =>
        '<button type="button" data-tab="' +
        id +
        '" ' +
        (id === tab ? 'aria-current="page" class="active"' : "") +
        ">" +
        esc(l) +
        "</button>",
    )
    .join("");
  const farmer = user.role === "farmer";
  const tabTitle = tabs.find((t) => t[0] === tab)?.[1] || title;
  const toolbar =
    '<div class="workbar"><div class="section-head"><div><h1>' +
    esc(farmer ? title : tabTitle) +
    '</h1><p class="workspace-role">' +
    esc(
      user.role === "farmer"
        ? ""
        : user.role === "operator"
          ? "Programme staff"
          : user.role === "admin"
            ? "Administrator"
            : user.role === "sponsor"
              ? "Sponsor workspace"
              : user.role,
    ) +
    "</p></div>" +
    (farmer
      ? languagePicker()
      : '<span class="connection" role="status">Connected</span>') +
    "</div>" +
    (programmes.length
      ? '<div class="programme-control"><label for="programme">' +
        esc(ft("programme")) +
        '</label><select id="programme">' +
        programmes
          .map(
            (p) =>
              '<option value="' +
              esc(p.id) +
              '" ' +
              (p.id === selected ? "selected" : "") +
              ">" +
              esc(p.name + " · " + p.season) +
              "</option>",
          )
          .join("") +
        "</select></div>"
      : "") +
    (farmer
      ? partialNotice() +
        '<nav class="tabs" aria-label="Workspace sections">' +
        navButtons +
        "</nav>"
      : "") +
    "</div>";
  const navigation = farmer
    ? ""
    : '<aside class="workspace-nav" aria-label="Workspace navigation"><nav class="side-nav" aria-label="Workspace sections">' +
      navButtons +
      '</nav><div class="mobile-nav"><label for="workspace-section">Section</label><select id="workspace-section">' +
      tabs
        .map(
          ([id, l]) =>
            '<option value="' +
            id +
            '" ' +
            (id === tab ? "selected" : "") +
            ">" +
            esc(l) +
            "</option>",
        )
        .join("") +
      "</select></div></aside>";
  const admin =
    user.role === "admin" && tab === "overview"
      ? adminPanel()
      : user.role === "operator" && tab === "overview"
        ? group(
            action(
              "Create programme",
              ask(
                "New programme",
                textf("name", "Programme name") +
                  textf("season", "Season") +
                  textf("geography", "Geography"),
                async (v) => {
                  let r = await v2(
                    "/organizations/" + user.org_id + "/programmes",
                    "POST",
                    v,
                  );
                  selected = r.id;
                  tab = "offers";
                },
              ),
              true,
            ),
          )
        : "";
  app.innerHTML =
    '<div class="workspace ' +
    (farmer ? "farmer-workspace" : "staff-workspace") +
    '">' +
    navigation +
    '<section class="workspace-main">' +
    toolbar +
    admin +
    '<div id="workspace-content" class="loading-state" role="status">' +
    esc(ft("loading")) +
    "</div></section></div>";
  let content = "";
  try {
    if (user.role === "farmer") content = await farmerPage();
    else if (!current)
      content = empty(
        "No programme assigned. Create a programme or ask your administrator to assign access.",
      );
    else if (tab === "overview")
      content =
        (has("supervisor", "reporter")
          ? reportPanel(await get("/report"))
          : panel(
              esc(current.name),
              "<p>Choose an available section to manage your assigned tasks.</p>",
            )) +
        (has("supervisor") && current.status === "active"
          ? group(
              action(
                "Close programme",
                confirmReason("Close programme", "/close"),
              ),
            )
          : "");
    else {
      const pages = {
        offers: offersPage,
        sites: sitesPage,
        bookings: bookingsPage,
        inventory: inventoryPage,
        plans: plansPage,
        pickup: pickupPage,
        finance: financePage,
        staff: staffPage,
        outreach: outreachPage,
        audit: auditPage,
      };
      content = await pages[tab]();
    }
    if (token === viewToken) {
      const el = document.getElementById("workspace-content");
      el.className = "";
      el.removeAttribute?.("role");
      el.innerHTML = content;
    }
  } catch (e) {
    if (token === viewToken) {
      document.getElementById("workspace-content").innerHTML =
        '<div class="notice error" role="alert">' +
        esc(e.message) +
        " " +
        btn("Retry", "retry-workspace") +
        "</div>";
    }
  }
}
document.addEventListener("submit", async (e) => {
  const f = e.target;
  if (!["otp-form", "verify-form", "password-form"].includes(f.id)) return;
  e.preventDefault();
  const b = e.submitter;
  b.disabled = true;
  const v = values(f);
  try {
    if (f.id === "otp-form") {
      await sendOTP(v.channel, v.contact);
      return;
    }
    if (f.id === "password-form") {
      useSession(
        await api("/auth/password/login", "POST", {
          channel: v.channel,
          contact: v.contact,
          password: v.password,
        }),
      );
      await dashboard();
      return;
    }
    if (authMode === "register" || authMode === "reset") {
      if (v.password !== v.confirm_password)
        throw Error("Passwords must match.");
      useSession(
        await api("/auth/password/setup", "POST", {
          challenge_id: challenge,
          code: v.code,
          password: v.password,
          intent: authMode,
          language: locale,
        }),
      );
    } else {
      useSession(
        await api("/auth/otp/verify", "POST", {
          challenge_id: challenge,
          code: v.code,
          existing_only: true,
        }),
      );
    }
    await dashboard();
  } catch (err) {
    const box = document.getElementById("auth-error");
    if (box) {
      box.hidden = false;
      box.textContent = err.message;
    } else notify(err.message);
    b.disabled = false;
  }
});
document.addEventListener("change", async (e) => {
  if (e.target.id === "ui-language") {
    const l = e.target.value;
    try {
      if (!user) {
        const c = document.getElementById("contact"),
          ch = document.getElementById("channel");
        if (c?.value) contact = c.value;
        if (ch?.value) channel = ch.value;
      }
      if (user) {
        await api("/auth/language", "PUT", { language: l });
        user.language = l;
      }
      setLocale(l);
      if (user) await dashboard();
      else renderLogin();
    } catch (err) {
      notify(err.message);
    }
    return;
  }
  if (e.target.id === "workspace-section") {
    tab = e.target.value;
    try {
      await dashboard();
    } catch (err) {
      notify(err.message);
    }
    return;
  }
  if (e.target.id === "programme") {
    selected = e.target.value;
    try {
      await dashboard();
    } catch (err) {
      notify(err.message);
    }
  }
});
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  try {
    if (b.dataset.password) {
      const input = document.getElementById(b.dataset.password);
      if (input) {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        b.textContent = show ? "Hide" : "Show";
        b.setAttribute("aria-pressed", String(show));
        b.setAttribute("aria-label", show ? "Hide password" : "Show password");
      }
      return;
    }
    if (b.dataset.action === "retry-workspace") {
      await dashboard();
      return;
    }
    if (b.dataset.tab) {
      tab = b.dataset.tab;
      await dashboard();
      return;
    }
    if (b.dataset.op) {
      const fn = actions.get(b.dataset.op);
      if (fn) {
        b.disabled = true;
        try {
          await fn();
        } finally {
          b.disabled = false;
        }
      }
      return;
    }
    if (b.dataset.action?.startsWith("mode-")) {
      authMode = b.dataset.action.slice(5);
      challenge = null;
      renderLogin();
      return;
    }
    if (b.dataset.action === "change-contact") {
      challenge = null;
      renderLogin();
    }
    if (b.dataset.action === "resend") {
      b.disabled = true;
      try {
        await sendOTP(channel, contact);
      } finally {
        b.disabled = false;
      }
    }
  } catch (err) {
    notify(err.message);
  }
});
signout.addEventListener("click", async () => {
  try {
    await api("/auth/logout", "POST");
    ++viewToken;
    user = null;
    csrf = "";
    challenge = null;
    selected = null;
    current = null;
    tab = "overview";
    roles = [];
    authMode = "login";
    actions.clear();
    renderLogin();
  } catch (err) {
    notify(err.message);
  }
});
/* KAVACH_BOOTSTRAP */
(async () => {
  try {
    const r = await api("/auth/me");
    useSession(r);
    await dashboard();
  } catch (e) {
    renderLogin();
  }
})();
