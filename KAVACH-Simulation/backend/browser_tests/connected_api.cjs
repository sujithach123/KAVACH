// Executes the real application JS in a DOM-light test harness against a live FastAPI server.
// It checks renderer output and the actual request handlers, not browser layout.
const vm = require("node:vm"),
  fs = require("node:fs"),
  assert = require("node:assert/strict"),
  crypto = require("node:crypto");
const conf = JSON.parse(process.env.KAVACH_TEST_CONFIG);
const el = {
  innerHTML: "",
  hidden: false,
  addEventListener() {},
  classList: { add() {}, remove() {} },
};
const document = { getElementById: () => el, addEventListener() {} };
let requests = [];
const ctx = vm.createContext({
  document,
  console,
  crypto: crypto.webcrypto,
  Intl,
  Date,
  Map,
  Set,
  FormData,
  clearTimeout,
  setTimeout,
  confirm: () => true,
  fetch: async (path, opts = {}) => {
    requests.push([opts.method || "GET", path]);
    return fetch(conf.origin + path, {
      ...opts,
      headers: { ...opts.headers, cookie: "kavach_session=" + conf.session },
    });
  },
});
vm.runInContext(fs.readFileSync("backend/static/languages.js", "utf8"), ctx);
let script = fs.readFileSync("backend/static/app.js", "utf8");
script = script.slice(0, script.lastIndexOf("/* KAVACH_BOOTSTRAP */"));
vm.runInContext(script, ctx);
const run = (code) => vm.runInContext(code, ctx);
(async () => {
  run("renderLogin()");
  assert.match(el.innerHTML, /id="password-form"/);
  assert.match(el.innerHTML, /Create account/);
  run('authMode="register";renderLogin()');
  assert.match(el.innerHTML, /id="otp-form"/);
  run('challenge="mock-otp";renderLogin()');
  assert.match(el.innerHTML, /id="confirm_password"/);
  run('authMode="reset";renderLogin()');
  assert.match(el.innerHTML, /Reset password/);
  run('authMode="otp";renderLogin()');
  assert.match(el.innerHTML, /id="verify-form"/);
  assert.doesNotMatch(el.innerHTML, /id="password"/);
  run('challenge=null;authMode="login";');
  await run(
    '(async()=>{let r=await api("/auth/me");user=r.user;csrf=r.csrf_token;await dashboard()})()',
  );
  assert.match(el.innerHTML, /Distribution outcomes/);
  for (const [tab, needle] of [
    ["offers", "Groundnut"],
    ["sites", "Main desk"],
    ["bookings", "North"],
    ["inventory", "Supplier A"],
    ["plans", "Combined feasible"],
    ["pickup", "Main desk"],
    ["finance", "Expense register"],
    ["staff", "Programme team"],
    ["outreach", "Outreach checks"],
    ["audit", "Audit log"],
  ]) {
    await run("tab=" + JSON.stringify(tab) + ";dashboard()");
    assert.ok(
      el.innerHTML.includes(needle),
      tab + ": " + el.innerHTML.slice(0, 300),
    );
  }
  // Click the exact callback associated with a V2 review and reservation.
  await run('tab="bookings";dashboard()');
  assert.match(el.innerHTML, /Review/);
  const click = async (label) => {
    const re = new RegExp(
      'data-op="([^"]+)">' + label.replaceAll("&", "&amp;") + "</button>",
    );
    const match = el.innerHTML.match(re);
    assert.ok(match, label);
    await run("actions.get(" + JSON.stringify(match[1]) + ")()");
  };
  // Replace only dialog display in the test: retain the actual submit callback.
  run(
    "formModal=(title,body,handler)=>{globalThis.testHandler=handler;globalThis.testBody=body}",
  );
  await click("Review");
  await run('testHandler({decision:"eligible|approved_policy"})');
  await run('tab="plans";dashboard()');
  await click("Review & approve plan");
  await run('testHandler({route:"ordinary",reason:"Verified plan"})');
  await run('tab="bookings";dashboard()');
  await click("Reserve");
  const form = run("testBody");
  const selectValue = (id) => {
    const m = form.match(
      new RegExp('name="' + id + '"><option value="([^"]+)"'),
    );
    assert.ok(m, id);
    return m[1];
  };
  ctx.testValues = {
    lot_id: selectValue("lot_id"),
    slot_id: selectValue("slot_id"),
    decision_id: selectValue("decision_id"),
    qty: "5",
    consent: "on",
  };
  await run("testHandler(testValues)");
  await run('tab="pickup";dashboard()');
  await click("Record pickup");
  await run(
    'testHandler({qty:"5",occurred_day:today(),physically_handed_over:"on",late_reason:""})',
  );
  await run('tab="overview";dashboard()');
  assert.match(el.innerHTML, /Net collected/);
  const r = await run('get("/report")');
  assert.equal(r.net_collected, 5);
  assert.ok(
    requests.filter(([m, p]) => m === "POST" && p.startsWith("/api/v2"))
      .length >= 5,
  );
  // Farmer session sees their own booking and the new operational offer.
  conf.session = conf.farmerSession;
  await run(
    '(async()=>{let r=await api("/auth/me");user=r.user;csrf=r.csrf_token;tab="overview";await dashboard()})()',
  );
  assert.match(el.innerHTML, /Request seed/);
  await run('tab="bookings";dashboard()');
  assert.match(el.innerHTML, /collected/i);
  assert.equal(run("KAVACH_LANGUAGES.length"), 23);
  for (const [locale, expected] of [
    ["hi", "मेरे अनुरोध"],
    ["ta", "எனது கோரிக்கைகள்"],
    ["te", "నా అభ్యర్థనలు"],
    ["ur", "میری درخواستیں"],
  ]) {
    await run("setLocale(" + JSON.stringify(locale) + ");dashboard()");
    assert.ok(el.innerHTML.includes(expected), locale + " translation missing");
  }
  await run('api("/auth/language","PUT",{language:"ta"})');
  assert.equal((await run('api("/auth/me")')).user.language, "ta");
  assert.equal(
    run(
      "KAVACH_LANGUAGES.every(([code])=>Object.keys(KAVACH_DICT[code]||{}).length>=18)",
    ),
    true,
  );
  console.log(
    "PASS — ten staff screens, farmer screens, actual UI review/approval/reservation/collection callbacks, persisted net collection of 5.",
  );
  clearTimeout(run("timeout"));
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
