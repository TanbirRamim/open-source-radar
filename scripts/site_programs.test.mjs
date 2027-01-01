import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const context = { window: {}, URLSearchParams, Intl };
vm.runInNewContext(read("../site/assets/programs.js"), context);
const P = context.window.RadarPrograms;
// The same cases scripts/test_programs.py runs against radar.py, so both sides agree.
const CASES = JSON.parse(read("./programs_test_cases.json"));
const plain = (value) => JSON.parse(JSON.stringify(value));
const day = (iso) => P.dayNumber(iso);
const realPrograms = JSON.parse(read("../data/programs.json"));
const confirmed = (program) => ({ ...program, dates: program.dates.map((entry) => ({ ...entry, status: "confirmed" })) });
// An LKMP-like program: applications open on a day with no closing day published. radar.py's
// fill_open_ends() sets `until` to the day before the next date, as written here.
const OPENS = {
  id: "kernel", name: "Kernel Mentoring", kind: "mentorship", banner: true, paid: false, open_to: ["everyone"], region: "global",
  dates: [
    { label: "Spring applications open", type: "opens", start: "2027-01-11", until: "2027-03-14", status: "confirmed" },
    { label: "Spring session", type: "info", start: "2027-03-15", end: "2027-08-15", status: "confirmed" },
    { label: "Summer applications open", type: "opens", start: "2027-04-12", until: "2027-06-13", status: "confirmed" },
    { label: "Summer session", type: "info", start: "2027-06-14", end: "2027-11-14", status: "confirmed" },
  ],
};

test("countdowns and sentences match the shared cases", () => {
  for (const group of CASES.dates) {
    for (const item of group.cases) {
      const today = day(item.today);
      const label = `${group.entry.label} on ${item.today}`;
      assert.equal(P.dateState(group.entry, today), item.state, label);
      assert.deepEqual(plain(P.countdown(group.entry, today)), { text: item.countdown, tone: item.tone }, label);
      assert.equal(P.sentence(group.entry, today), item.sentence, label);
    }
  }
});

test("sections and their order match the shared cases", () => {
  for (const item of CASES.sections) {
    const today = day(item.today);
    const sections = P.bucket(CASES.programs, today);
    for (const key of ["open", "soon", "later", "funding", "closed"]) {
      assert.deepEqual(plain(sections[key].map((program) => program.id)), item[key], `${key} on ${item.today}`);
    }
    assert.equal(P.laterHeading(sections.later, today), item.later_heading, item.today);
  }
});

test("the answer at the top follows the visitor's date, as in radar.py", () => {
  for (const item of CASES.answer.cases) {
    assert.equal(P.answer(CASES.answer.programs, day(item.today)), item.text, item.today);
  }
});

test("with the real data the answer never names a deadline that has passed", () => {
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  for (let today = day("2027-01-01"); today <= day("2027-12-31"); today++) {
    const text = P.answer(realPrograms, today);
    const named = text.match(/Next deadline of the other programs: .*?, (\d+) (\w{3}) (\d{4})\./);
    if (!named) continue;
    const at = Date.UTC(Number(named[3]), months.indexOf(named[2]), Number(named[1])) / 86400000;
    assert.ok(at >= today, `${named[0]} on ${new Date(today * 86400000).toISOString().slice(0, 10)}`);
  }
  assert.doesNotMatch(P.answer(realPrograms, day("2027-01-01")), /Social Winter of Code/);
});

test("the preparation step follows the visitor's date, as in radar.py", () => {
  const { steps, cases } = CASES.prepare;
  for (const item of cases) {
    assert.deepEqual(P.currentStep(steps, day(item.today)), item.step === null ? null : steps[item.step], item.today);
  }
});

test("the page rewrites the answer and the preparation step for the visitor's own day", () => {
  const { steps } = CASES.prepare;
  const programs = CASES.answer.programs.map((program) =>
    ({ kind: "mentorship", checked: "2026-12-25", open_to: ["everyone"], region: "global", ...program }));
  const lead = { textContent: "Built yesterday.", hidden: false };
  const lines = steps.map((step) => ({ dataset: { stepStart: step.start, stepEnd: step.end }, hidden: true }));
  const card = {
    id: "gsoc", querySelector: () => null,
    querySelectorAll: (selector) => (selector.startsWith(".program-now") ? lines : []),
  };
  const list = { append() {} };
  const sections = ["open", "soon", "later", "funding", "closed"].map((key) =>
    ({ dataset: { section: key }, querySelector: (selector) => (selector === ".program-list" ? list : null) }));
  const elements = { answer: lead, "programs-data": { textContent: JSON.stringify(programs) } };
  const visit = (iso) => {
    const [year, month, date] = iso.split("-").map(Number);
    // Late in the evening on the visitor's clock, whatever day it is in UTC.
    class Clock extends Date { constructor(...args) { super(...(args.length ? args : [year, month - 1, date, 23, 30])); } }
    vm.runInNewContext(read("../site/assets/programs.js"), {
      window: {}, URLSearchParams, Intl, Date: Clock,
      document: {
        readyState: "complete", getElementById: (id) => elements[id] || null,
        querySelectorAll: (selector) => (selector.startsWith("li.program") ? [card] : sections),
      },
    });
  };
  visit("2027-01-01");
  assert.equal(lead.textContent, CASES.answer.cases.find((item) => item.today === "2027-01-01").text);
  assert.deepEqual(lines.map((line) => line.hidden), [false, true, true]);
  visit("2027-02-18");
  assert.deepEqual(lines.map((line) => line.hidden), [true, false, true]);
  visit("2027-09-03");
  assert.equal(lead.hidden, true);
  assert.deepEqual(lines.map((line) => line.hidden), [true, true, true]);
});

test("programs with only milestones go by the next one, as in radar.py", () => {
  const program = { kind: "mentorship", dates: [
    { label: "Spring applications open", type: "info", start: "2027-01-11", status: "confirmed" },
    { label: "Spring session", type: "info", start: "2027-03-15", end: "2027-08-15", status: "confirmed" },
  ] };
  assert.equal(P.section(program, day("2026-12-25")), "soon");
  assert.equal(P.section(program, day("2026-10-01")), "later");
  assert.equal(P.section(program, day("2027-02-01")), "soon");
  assert.equal(P.section(program, day("2027-04-01")), "closed");
  assert.equal(P.sentence(program.dates[0], day("2026-12-25")), "Spring applications open in 17 days");
});

test("an opens date counts as open until the next date starts, and never says passed while open", () => {
  const sections = {
    "2026-10-01": "later", "2026-12-25": "soon", "2027-01-11": "open", "2027-03-14": "open",
    "2027-03-15": "soon", "2027-04-20": "open", "2027-06-14": "closed",
  };
  for (const [iso, section] of Object.entries(sections)) assert.equal(P.section(OPENS, day(iso)), section, iso);
  const today = day("2027-01-20");
  assert.deepEqual(plain(P.headline(OPENS, today)), { text: "Spring applications open now", tone: "good" });
  assert.deepEqual(plain(P.countdown(OPENS.dates[0], today)), { text: "Open now", tone: "good" });
  assert.equal(P.isPast(OPENS.dates[0], today), false);
  assert.equal(P.isPast(OPENS.dates[0], day("2027-03-15")), true);
  assert.equal(P.headline(OPENS, day("2027-03-20")).text, "Summer applications open in 23 days");
  // A window with a closing day is more urgent than an opens date with none.
  const both = { ...OPENS, dates: [OPENS.dates[0], { label: "Travel grants", type: "apply", start: "2027-01-15", end: "2027-02-01", status: "confirmed" }] };
  assert.equal(P.nextDate(both, today).label, "Travel grants");
});

test("the banner picks an open window closing soonest, else one opening within 21 days", () => {
  for (const item of CASES.banner) {
    const pick = P.pickSeason(CASES.programs, day(item.today));
    if (item.pick === null) {
      assert.equal(pick, null, item.today);
      continue;
    }
    assert.deepEqual(
      { id: pick.program.id, label: pick.entry.label, state: pick.state, days: pick.days },
      item.pick,
      item.today,
    );
  }
});

test("the banner ignores funding, programs not marked banner, and broken data", () => {
  const today = day("2027-01-20");
  const open = { label: "Applications", type: "apply", start: "2027-01-10", end: "2027-01-25", status: "confirmed" };
  assert.equal(P.pickSeason([{ id: "f", name: "F", kind: "funding", banner: true, dates: [open] }], today), null);
  assert.equal(P.pickSeason([{ id: "m", name: "M", kind: "mentorship", dates: [open] }], today), null);
  assert.equal(P.pickSeason([null, { id: "x", banner: true }], today), null);
  // A far-off one-day deadline is "open" but not news yet.
  const deadline = { label: "Deadline", type: "apply", start: "2027-06-01", status: "confirmed" };
  assert.equal(P.pickSeason([{ id: "d", name: "D", kind: "mentorship", banner: true, dates: [deadline] }], today), null);
});

test("the banner only states confirmed dates, and never an opens date that is already open", () => {
  const expected = { id: "e", name: "E", kind: "event", banner: true, dates: [
    { label: "Event", type: "event", start: "2027-10-01", end: "2027-10-31", status: "expected" },
  ] };
  assert.equal(P.pickSeason([expected], day("2027-10-05")), null);
  assert.equal(P.pickSeason([confirmed(expected)], day("2027-10-05"))?.program.id, "e");
  const soon = P.pickSeason([OPENS], day("2026-12-25"));
  assert.deepEqual({ label: soon.entry.label, state: soon.state, days: soon.days }, { label: "Spring applications open", state: "before", days: 17 });
  assert.equal(P.seasonMessage(soon, "en").key, "season.opens");
  assert.equal(P.pickSeason([OPENS], day("2027-01-20")), null);
});

test("with the real data the banner shows GSoC in late March and 24 Pull Requests in December, from confirmed dates only", () => {
  const march = P.pickSeason(realPrograms, day("2027-03-20"));
  assert.equal(march?.program.id, "gsoc");
  assert.equal(march.state, "open");
  const december = P.pickSeason(realPrograms, day("2027-12-10"));
  assert.equal(december?.program.id, "24-pull-requests");
  // Hacktoberfest 2027 isn't announced yet, so its expected dates stay off the banner.
  assert.notEqual(P.pickSeason(realPrograms, day("2027-10-10"))?.program.id, "hacktoberfest");
  for (let today = day("2026-12-25"); today <= day("2027-12-31"); today++) {
    const pick = P.pickSeason(realPrograms, today);
    if (pick) assert.equal(pick.entry.status, "confirmed", `${pick.program.id} on day ${today}`);
  }
});

test("banner messages use the translated sentence keys and the program's Radar link", () => {
  const program = CASES.programs.find((item) => item.id === "summer");
  const pick = P.pickSeason([program], day("2027-03-20"));
  const message = plain(P.seasonMessage(pick, "en"));
  assert.deepEqual(message, {
    key: "season.closes",
    values: { when: "in 10 days" },
    name: "Summer Code",
    href: "programs/#summer",
    prepare: { href: "beginner/gsoc/", key: "season.gsoc" },
  });
  assert.equal(P.seasonMessage(P.pickSeason([program], day("2027-03-30")), "en").values.when, "today");
  assert.equal(P.seasonMessage(P.pickSeason([program], day("2027-03-01")), "en").key, "season.opens");
  const october = confirmed(CASES.programs.find((item) => item.id === "october"));
  const running = plain(P.seasonMessage(P.pickSeason([october], day("2027-10-05")), "en"));
  assert.equal(running.key, "season.until");
  assert.deepEqual(running.values, { date: "October 31" });
  assert.deepEqual(running.prepare, { href: "?level=beginner", key: "season.beginner" });
  assert.equal(P.seasonMessage(P.pickSeason([october], day("2027-09-20")), "en").key, "season.starts");
  // Mid-sentence words stay lowercase ("Ngày mai" in Vietnamese).
  assert.equal(P.seasonMessage(P.pickSeason([program], day("2027-03-29")), "vi").values.when, "ngày mai");
});

test("filters read from and write to the URL", () => {
  assert.deepEqual(plain(P.readFilters("?paid=1&students=1&region=India")), {
    region: "india", paid: true, students: true, everyone: false, underrepresented: false,
  });
  assert.equal(P.filtersQuery(P.readFilters("?region=india&paid=1")), "?paid=1&region=india");
  assert.equal(P.filtersQuery(P.readFilters("")), "");
  assert.equal(P.isFiltered(P.readFilters("?paid=0")), false);
  assert.equal(P.isFiltered(P.readFilters("?underrepresented=1")), true);
});

test("each filter narrows the list, and a region keeps worldwide programs", () => {
  const ids = (search) => CASES.programs.filter((program) => P.matches(program, P.readFilters(search))).map((p) => p.id);
  assert.deepEqual(ids(""), ["summer", "october", "intern", "anytime", "grants", "gone"]);
  assert.deepEqual(ids("?paid=1"), ["summer", "intern", "grants"]);
  // Programs open to everyone are open to students too.
  assert.deepEqual(ids("?students=1"), ["summer", "october", "intern", "anytime", "grants", "gone"]);
  assert.deepEqual(ids("?everyone=1"), ["october", "anytime", "grants"]);
  assert.deepEqual(ids("?underrepresented=1"), ["intern"]);
  assert.deepEqual(ids("?region=india"), ["summer", "october", "intern", "anytime", "grants"]);
  assert.deepEqual(ids("?region=china"), ["summer", "october", "intern", "grants", "gone"]);
  assert.deepEqual(ids("?region=elsewhere"), ["summer", "october", "intern", "grants"]);
  assert.deepEqual(ids("?paid=1&students=1&region=elsewhere"), ["summer", "intern", "grants"]);
  assert.deepEqual(ids("?students=1&underrepresented=1"), ["intern"]);
  const europe = { id: "eu", paid: true, open_to: ["everyone"], region: "Europe" };
  const germany = { id: "de", paid: true, open_to: ["everyone"], region: "Germany" };
  const near = (search) => [europe, germany].filter((p) => P.matches(p, P.readFilters(search))).map((p) => p.id);
  assert.deepEqual(near("?region=germany"), ["eu", "de"]);
  assert.deepEqual(near("?region=europe"), ["eu"]);
  assert.deepEqual(near("?region=india"), []);
  // A worldwide program that leaves some places out is hidden there, and only there.
  const fellowship = { id: "mlh", paid: true, open_to: ["everyone"], region: "global", not_open_in: ["India"] };
  assert.equal(P.matches(fellowship, P.readFilters("?region=india")), false);
  assert.equal(P.matches(fellowship, P.readFilters("?region=germany")), true);
  assert.equal(P.matches(fellowship, P.readFilters("")), true);
});

test("the live region says how many programs a filter shows, and when none match", () => {
  assert.equal(P.filterStatus(25, 25, false), "Showing all 25 programs.");
  assert.equal(P.filterStatus(12, 25, true), "Showing 12 of 25 programs.");
  assert.equal(P.filterStatus(0, 25, true), "No program matches these filters.");
});

test("rolling programs lead with 'apply any time' even when a batch date is listed", () => {
  const program = { rolling: true, dates: [{ label: "Spring 2027 batch", type: "info", start: "2027-01-25", end: "2027-04-16" }] };
  assert.deepEqual(plain(P.headline(program, day("2026-12-25"))), { text: "You can apply any time", tone: "good" });
});

test("staleness, past dates and day numbers", () => {
  const program = { checked: "2026-08-01" };
  assert.equal(P.isStale(program, day("2026-11-29")), false);
  assert.equal(P.isStale(program, day("2026-11-30")), true);
  const milestone = { label: "Announced", type: "info", start: "2027-02-18" };
  assert.equal(P.isPast(milestone, day("2027-02-18")), false);
  assert.equal(P.isPast(milestone, day("2027-02-19")), true);
  assert.equal(day("2027-03-30") - day("2027-03-15"), 15);
  // The visitor's calendar date, whatever the time of day.
  assert.equal(P.todayNumber(new Date(2027, 2, 30, 23, 59)), day("2027-03-30"));
  assert.equal(P.todayNumber(new Date(2027, 2, 30, 0, 1)), day("2027-03-30"));
});

test("the home page loads programs.js before app.js and app.js has no hard-coded season", () => {
  const index = read("../site/issues/index.html");
  assert.ok(index.indexOf("assets/programs.js") < index.indexOf("assets/app.js"));
  const app = read("../site/assets/app.js");
  assert.match(app, /fetch\(fromRoot\("data\/programs\.json"\)/);
  assert.doesNotMatch(app, /month === 1[01]/);
  assert.doesNotMatch(app, /24pullrequests/);
});
