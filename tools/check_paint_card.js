/*
 * Checks for the paint card's layout and pointer handling: node tools/check_paint_card.js
 *
 * The card is a custom element, so the Python suite cannot reach it and CI does
 * not run this. Run it by hand after changing the grid, the hit test or the
 * pointer handlers. It loads the real card file into a vm with a small DOM stub
 * and exercises the pure logic: no browser, no Home Assistant, no light.
 *
 * The property that matters most is the round trip. Every LED must come back
 * from the hit test at the position it was drawn, in every grid arrangement,
 * or painting lands on the wrong LED.
 *
 * Mind what that proves, though: consistency, not correctness. The hit test and
 * the drawing both read the same _layout(), so breaking the layout itself keeps
 * them agreeing and every round trip still passes. Checked by hand: forcing the
 * serpentine flag off leaves all five round trips green and is caught only by
 * the explicit _cellOf expectations. Keep adding those for new arrangements.
 */
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const CARD_FILE = path.join(__dirname, "..", "custom_components", "lednetwf_ble",
  "frontend", "lednetwf-paint-card.js");
const src = fs.readFileSync(CARD_FILE, "utf8");

const registry = new Map();
const ctx = {
  HTMLElement: class {},
  customElements: { get: (n) => registry.get(n), define: (n, c) => registry.set(n, c) },
  window: { innerHeight: 800, devicePixelRatio: 1 },
  requestAnimationFrame: () => 0,
  setTimeout: (fn, ms) => ({ fn, ms }),   // the send queue is never flushed here
  clearTimeout: () => {},
  ResizeObserver: class { observe() {} disconnect() {} },
  console,
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);

const Card = registry.get("lednetwf-paint-card");
if (!Card) throw new Error("card did not register");

function card(ledCount, config) {
  const c = Object.create(Card.prototype);
  c._ledCount = ledCount;
  c._config = config;
  c._groupsOn = true;
  c._locked = false;
  c._canvas = { clientWidth: 360 };
  c._layoutKey = null;
  return c;
}

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) { failures++; console.log(`FAIL ${name}\n  got  ${JSON.stringify(got)}\n  want ${JSON.stringify(want)}`); }
  else console.log(`ok   ${name}`);
}

// --- no groups: the plain grid, serpentine as before ---
const plain = card(25, { columns: 10, serpentine: true });
check("plain led 1", plain._cellOf(1), [0, 0]);
check("plain led 10", plain._cellOf(10), [0, 9]);
check("plain led 11 (row 1 flipped)", plain._cellOf(11), [1, 9]);
check("plain led 20", plain._cellOf(20), [1, 0]);
check("plain led 21 (row 2 normal)", plain._cellOf(21), [2, 0]);
check("plain rows", plain._layout().rows.length, 3);

// serpentine off
const straight = card(25, { columns: 10, serpentine: false });
check("straight led 11", straight._cellOf(11), [1, 0]);

// --- round trip: every LED must be found again by a hit test at its centre ---
function roundTrip(c, label) {
  const columns = c._columns();
  const cell = 360 / columns;
  const { tops, headingHeight } = c._rowGeometry(cell);
  c._canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 360 });
  const bad = [];
  for (let led = 1; led <= c._ledCount; led++) {
    const [row, col] = c._cellOf(led);
    const x = col * cell + cell / 2;
    const y = tops[row] + cell / 2;
    const got = c._ledAt({ clientX: x, clientY: y });
    if (got !== led) bad.push([led, got]);
  }
  check(`${label}: every LED round trips`, bad, []);
}
roundTrip(plain, "plain");
roundTrip(straight, "straight");

// --- groups ---
const groups = [{ name: "Front Eave", from: 6, to: 15 }, { name: "Wall", from: 16, to: 17 }];
const g = card(25, { columns: 5, serpentine: true, groups });
const rows = g._layout().rows.map((r) => (r.type === "heading" ? `H:${r.text}` : `L:${r.leds[0]}-${r.leds[r.leds.length - 1]}`));
check("group rows", rows, [
  "L:1-5",                     // before the first group
  "H:Front Eave", "L:6-10", "L:11-15",
  "H:Wall", "L:16-17",
  "L:18-22", "L:23-25",        // after the last group
]);
// row 0 is LEDs 1-5, row 1 the heading, so the group's first row is row 2
check("group starts on the left", g._cellOf(6), [2, 0]);
check("second row of a group flips", g._cellOf(11), [3, 4]);
roundTrip(g, "groups");

// a heading is not paintable
{
  const cell = 360 / 5;
  const { tops, headingHeight } = g._rowGeometry(cell);
  g._canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 360 });
  check("heading paints nothing", g._ledAt({ clientX: 10, clientY: tops[1] + headingHeight / 2 }), null);
}

// groups off: back to the plain grid
const off = card(25, { columns: 5, serpentine: true, groups });
off._groupsOn = false;
check("groups off has no headings", off._layout().rows.every((r) => r.type === "leds"), true);
roundTrip(off, "groups off");

// --- bad config is survivable ---
const messy = card(20, { columns: 5, groups: [
  { name: "B", from: 10, to: 14 },
  { name: "A", from: 1, to: 5 },
  { name: "overlap", from: 3, to: 12 },
  { name: "past the end", from: 50, to: 60 },
  { name: "reversed", to: 17, from: 19 },
  null, "nonsense", { name: "no range" },
]});
// Overlaps are trimmed to the group that starts first, so every LED belongs
// to exactly one group and no configured name disappears.
check("messy groups cleaned", messy._configuredGroups(),
  [{ name: "A", from: 1, to: 5 }, { name: "overlap", from: 6, to: 12 },
   { name: "B", from: 13, to: 14 }, { name: "reversed", from: 17, to: 19 }]);
roundTrip(messy, "messy");

// no groups key at all
const none = card(12, { columns: 4 });
check("no groups configured", none._configuredGroups(), []);
check("groups: not a list", card(12, { columns: 4, groups: "nope" })._configuredGroups(), []);


// --- lock default and cancelled strokes (beta9) ---
function painter(ledCount) {
  const c = card(ledCount, { columns: 10, serpentine: false });
  c._pixels = new Map();
  c._pending = new Map();
  c._inflight = new Map();
  c._brush = [0, 100, 100];
  c._tool = "brush";
  c._supported = true;
  c._timer = null;
  c._frame = 1;                         // suppress drawing
  c._canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 360 });
  c._canvas.setPointerCapture = () => {};
  c._root = { querySelector: () => null, querySelectorAll: () => [] };
  return c;
}

// A stroke the browser cancels leaves nothing queued for the light.
{
  const c = painter(30);
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  check("pointerdown queues one LED", c._pending.size, 1);
  c._onPointerCancel();
  check("pointercancel drops the queued LED", c._pending.size, 0);
  check("pointercancel clears the drag", c._drag, null);
}

// A stroke the user finishes normally keeps what it painted.
{
  const c = painter(30);
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  c._onPointerUp();
  check("pointerup keeps the painted LED", c._pending.size, 1);
}

// Locked: a touch paints nothing at all.
{
  const c = painter(30);
  c._locked = true;
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  check("locked paints nothing", c._pending.size, 0);
}

// The default follows the pointer, not a setting.
{
  const saved = ctx.window.matchMedia;
  ctx.window.matchMedia = (q) => ({ matches: q.includes("coarse") });
  check("touch starts locked", vm.runInContext("touchFirst()", ctx), true);
  ctx.window.matchMedia = () => ({ matches: false });
  check("mouse starts unlocked", vm.runInContext("touchFirst()", ctx), false);
  ctx.window.matchMedia = saved;
  check("no matchMedia starts unlocked", vm.runInContext("touchFirst()", ctx), false);
}

// --- touch arbitration: paint or scroll, decided on the first move (beta11) ---
//
// The canvas is pan-y, so a swipe scrolls the dashboard unless the card claims
// the gesture by calling preventDefault() on the FIRST touchmove. These check
// which way each gesture goes, and that a gesture given to the page leaves
// nothing queued for the light.

function touchPainter() {
  const c = painter(30);
  c._showClaimed = () => {};            // no real canvas classList here
  return c;
}

function move(dx, dy) {
  let vetoed = false;
  return {
    event: { touches: [{ clientX: 18 + dx, clientY: 18 + dy }], cancelable: true,
             preventDefault() { vetoed = true; } },
    claimed: () => vetoed,
  };
}

// A swipe straight down is a scroll: not claimed, and the LED is given back.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  check("a swipe queues an LED before the decision", c._pending.size, 1);
  const m = move(0, 40);
  c._onTouchMove(m.event);
  check("a swipe down is not claimed", m.claimed(), false);
  check("a swipe down undoes the LED", c._pending.size, 0);
  check("a swipe down ends the stroke", c._drag, null);
}

// A stroke across the grid is a paint, with no hold needed.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  const m = move(40, 2);
  c._onTouchMove(m.event);
  check("a sideways stroke is claimed", m.claimed(), true);
  check("a sideways stroke keeps the LED", c._pending.size, 1);
}

// A diagonal that is mostly downward belongs to the page.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  const m = move(10, 30);
  c._onTouchMove(m.event);
  check("a mostly-down diagonal is not claimed", m.claimed(), false);
}

// Holding still first claims even a straight downward stroke.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onPointerDown({ clientX: 18, clientY: 18, button: 0, pointerId: 1, preventDefault() {} });
  c._touch.held = true;                 // the hold timer has fired
  const m = move(0, 40);
  c._onTouchMove(m.event);
  check("a held stroke down is claimed", m.claimed(), true);
  check("a held stroke keeps the LED", c._pending.size, 1);
}

// Once claimed, later moves keep vetoing so the scroller never takes over.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onTouchMove(move(40, 0).event);
  const later = move(40, 60);
  c._onTouchMove(later.event);
  check("a claimed gesture keeps vetoing", later.claimed(), true);
}

// Once given to the page, later moves are left alone.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  c._onTouchMove(move(0, 40).event);
  const later = move(2, 90);
  c._onTouchMove(later.event);
  check("a surrendered gesture is not re-claimed", later.claimed(), false);
}

// Screen noise must not spend the one chance to claim the gesture.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  const jitter = move(1, 1);
  c._onTouchMove(jitter.event);
  check("a 1px twitch decides nothing", c._touch.decided, false);
  check("a 1px twitch is not claimed", jitter.claimed(), false);
  c._touch.held = true;                 // the hold timer fires while still
  const real = move(0, 40);
  c._onTouchMove(real.event);
  check("the hold still wins after a twitch", real.claimed(), true);
}

// Two fingers are the page's: pinch-zoom must not be stolen.
{
  const c = touchPainter();
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }, { clientX: 90, clientY: 90 }] });
  check("two fingers start no stroke", c._touch, undefined);
}

// Locked still arbitrates nothing at all.
{
  const c = touchPainter();
  c._locked = true;
  c._onTouchStart({ touches: [{ clientX: 18, clientY: 18 }] });
  check("locked starts no touch stroke", c._touch, undefined);
}

// Heading rows count towards the automatic column choice, so a card with
// groups aims for the same share of the screen as one without.
{
  const plain = card(90, {});
  const grouped = card(90, { groups: [
    { name: "A", from: 1, to: 30 }, { name: "B", from: 31, to: 60 }, { name: "C", from: 61, to: 90 },
  ] });
  for (const c of [plain, grouped]) c._canvas.clientWidth = 360;
  check("groups do not make the grid taller", grouped._columns() >= plain._columns(), true);
}

console.log(failures ? `\n${failures} FAILED` : "\nall passed (including the touch-arbitration checks)");
process.exit(failures ? 1 : 0);
