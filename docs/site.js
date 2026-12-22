"use strict";
const $ = (s) => document.querySelector(s);
const make = (parent, n, fn) => { for (let k = 0; k < n; k++) { const i = document.createElement("i"); fn(i, k); parent.append(i); } };

// Front page: an example stream you can go through. All of it is made up, and says so.
if ($("[data-try]")) {
  const clips = [
    { at: "0:21:40", x: .1, title: "Wait for it", score: 81, why: "Chat went from quiet to full speed in four seconds." },
    { at: "1:08:12", x: .3, title: "I found it", score: 88, why: "Chat typed POG and the streamer yelled right after a long quiet stretch." },
    { at: "1:55:03", x: .5, title: "Not ready for that", score: 96, why: "Screaming, laughing, and three viewers clipped it themselves." },
    { at: "2:40:31", x: .7, title: "Chef of the year", score: 74, why: "A funny line that chat repeated for a minute." },
    { at: "3:33:09", x: .9, title: "Do not look back", score: 91, why: "A jump scare. Chat filled up with question marks." },
  ];
  const art = [2, 3, 1, 4, 5], kept = new Set(), done = new Set();
  const spikes = $("[data-spikes]"), bars = $("[data-bars]"), n = 130;
  let on = 2, seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  make(bars, n, (i, k) => {
    let h = .07 + rnd() * .17;
    clips.forEach((c, j) => { const near = Math.abs(c.x - k / n) * n; if (near < 4) i.dataset.c = j; h = Math.max(h, c.score / 100 * Math.exp(-((near / 2.6) ** 2))); });
    i.style.height = `${h * 100}%`;
  });
  const draw = () => {
    const c = clips[on];
    $("[data-pic]").src = `art/clip-${art[on]}.svg`;
    $("[data-title]").textContent = c.title;
    const s = $("[data-score]"); s.textContent = c.score; s.className = c.score >= 80 ? "score" : "score mid";
    $("[data-why]").textContent = done.size === clips.length
      ? `Done. You kept ${kept.size} of ${clips.length}. In the app, those would be turning into videos now.`
      : `${c.at}, score ${c.score} out of 100. ${c.why}`;
    [...spikes.children].forEach((b, j) => {
      b.setAttribute("aria-pressed", j === on);
      b.textContent = clips[j].at.slice(0, 4) + (kept.has(j) ? " kept" : done.has(j) ? " skipped" : "");
    });
    for (const i of bars.children) if (i.dataset.c) i.style.background = +i.dataset.c === on ? "var(--ac)" : kept.has(+i.dataset.c) ? "#1d8f47" : done.has(+i.dataset.c) ? "" : "#7f9387";
  };
  clips.forEach((c, j) => { const b = document.createElement("button"); b.type = "button"; b.addEventListener("click", () => { on = j; draw(); }); spikes.append(b); });
  const decide = (keep) => {
    done.add(on); keep ? kept.add(on) : kept.delete(on);
    const left = clips.findIndex((_, j) => !done.has(j)), after = clips.findIndex((_, j) => j > on && !done.has(j));
    if (left >= 0) on = after >= 0 ? after : left;
    draw();
  };
  $("[data-keep]").addEventListener("click", () => decide(true));
  $("[data-skip]").addEventListener("click", () => decide(false));
  $("[data-try]").hidden = false;
  $(".try").classList.add("on");
  draw();
}

// Timeline: one bar a day, as tall as the number of versions that day (releases.js, made from the changelog).
if ($("[data-days]") && window.RELEASES) {
  const { days, total } = window.RELEASES, most = Math.max(...days.map((d) => d[1]));
  const parts = [...document.querySelectorAll(".when[data-from]")];
  const bars = $("[data-bars]"), range = $("[data-range]");
  const say = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
  make(bars, days.length, (i, k) => { i.style.height = `${Math.max(1.5, days[k][1] / most * 100)}%`; if (parts.some((p) => p.dataset.from === days[k][0])) i.className = "mark"; });
  document.querySelectorAll("[data-total]").forEach((e) => { e.textContent = total; });
  document.querySelectorAll("[data-count]").forEach((e) => { e.textContent = days.length; });
  const show = () => {
    const k = +range.value, [d, c, v] = days[k];
    [...bars.children].forEach((b, j) => b.classList.toggle("on", j === k));
    const text = c ? `${c} new version${c > 1 ? "s" : ""}, up to ${v}` : "A day off";
    $("[data-date]").textContent = say(d); $("[data-what]").textContent = text;
    range.setAttribute("aria-valuetext", `${say(d)}: ${text}`);
    const p = parts.findLast((x) => x.dataset.from <= d), a = $("[data-go]");
    a.href = `#${p.id}`; a.textContent = `Read: ${p.querySelector("h3").textContent}`;
  };
  range.max = days.length - 1; range.value = days.findIndex((d) => d[0] === "2026-11-19");
  range.addEventListener("input", show);
  bars.addEventListener("click", (e) => { const j = [...bars.children].indexOf(e.target); if (j >= 0) { range.value = j; show(); } });
  $("[data-days]").hidden = false;
  show();
}

// The newest version's number. If GitHub doesn't answer, the page just doesn't show one.
if ($("[data-version]")) {
  fetch("https://api.github.com/repos/allen1versonfr/ClipRadar/releases/latest")
    .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
    .then((rel) => document.querySelectorAll("[data-version]").forEach((e) => { e.textContent = ` Version ${rel.tag_name.replace(/^v/, "")}.`; }))
    .catch(() => {});
}
