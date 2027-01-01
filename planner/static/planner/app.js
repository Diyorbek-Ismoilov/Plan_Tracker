// The app's text in the chosen language, with {placeholders} filled in.
const strings = JSON.parse(document.getElementById("strings").textContent);
const tr = (text, values = {}) =>
  (strings[text] ?? text).replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole);

// AI requests are slow, so show a waiting screen when one starts.
const thinking = document.getElementById("thinking");
thinking.addEventListener("cancel", (event) => event.preventDefault());

document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !confirm(question)) {
    event.preventDefault();
    return;
  }
  const label = event.submitter?.dataset.thinking;
  if (label) {
    document.getElementById("thinking-text").textContent = label;
    thinking.showModal();
  }
});

// Picking a language reloads the page; the first time, it is translated.
const languageForm = document.querySelector("form.language");
languageForm.querySelector("select").addEventListener("change", () => {
  document.getElementById("thinking-text").textContent = languageForm.dataset.thinkingText;
  thinking.showModal();
  languageForm.submit();
});

// The browser's Back button can restore the page with the screen still open.
window.addEventListener("pageshow", () => thinking.close());

// Suggested answers fill in the text field below them.
function markChosen(input) {
  document.querySelectorAll(`[data-fill="${input.id}"]`).forEach((option) => {
    option.setAttribute("aria-pressed", option.textContent === input.value);
  });
}
document.querySelectorAll("[data-fill]").forEach((option) => {
  const input = document.getElementById(option.dataset.fill);
  option.addEventListener("click", () => {
    input.value = option.textContent;
    markChosen(input);
  });
  input.addEventListener("input", () => markChosen(input));
  markChosen(input);
});

// Progress chart: each finished task moves the line one step right and up, and
// each missed one (skipped for a later day) one step right and down.
const chart = document.getElementById("chart");
let points = chart ? JSON.parse(document.getElementById("history").textContent) : [];

function svg(name, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  if (text !== undefined) node.textContent = text;
  return node;
}

const countState = (state) => points.filter((p) => p.state === state).length;

// The line's height after each task. It never goes below zero.
function scores() {
  let score = 0;
  return points.map((p) => (score = Math.max(0, score + ({ done: 1, missed: -1 }[p.state] ?? 0))));
}

const describe = (p) => {
  const what = p.state === "done" ? p.when : p.state === "missed" ? tr("Missed") : tr("Not done yet");
  return `${tr("Day {n}", { n: p.day })} · ${what}`;
};

function drawChart() {
  if (!chart) return;
  const latest = points.at(-1);
  const missed = countState("missed");
  document.getElementById("chart-latest").textContent = latest
    ? tr("{done} done · {missed} missed", { done: countState("done"), missed })
    : "";
  document.getElementById("chart-rows").replaceChildren(
    ...points.map((point) => {
      const row = document.createElement("li");
      row.textContent = `${describe(point)}: ${point.task}`;
      return row;
    }),
  );
  chart.replaceChildren();
  chart.onpointermove = chart.onpointerleave = chart.onkeydown = chart.onblur = null;
  if (!latest) {
    const empty = document.createElement("p");
    empty.className = "chart-empty muted";
    empty.textContent = tr("Tick your first task and watch the line climb.");
    chart.append(empty);
    return;
  }

  const width = chart.clientWidth, height = 200;
  const left = 30, right = 14, top = 12, bottom = 26;
  // The chart is as wide and as tall as the whole plan, so the line only
  // reaches as far as you have got.
  const total = Math.max(Number(document.getElementById("plant").dataset.total), points.length);
  const heights = scores();
  const inner = width - left - right;
  const x = (i) => left + (i / total) * inner;
  const y = (count) => top + (1 - count / total) * (height - top - bottom);
  const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}` });

  const fade = svg("linearGradient", { id: "fade", x1: 0, y1: 0, x2: 0, y2: 1 });
  fade.append(svg("stop", { offset: 0, class: "fade-top" }), svg("stop", { offset: 1, class: "fade-bottom" }));
  root.append(fade);

  [0, Math.round(total / 2), total].forEach((count) => {
    root.append(
      svg("line", { x1: left, x2: width - right, y1: y(count), y2: y(count), class: "grid" }),
      svg("text", { x: left - 8, y: y(count) + 4, "text-anchor": "end" }, count),
    );
  });

  // Index 0 is the start (nothing done); index i is after the i-th task.
  const line = `M${left},${y(0)}` + heights.map((score, i) => `L${x(i + 1)},${y(score)}`).join("");
  root.append(
    svg("path", { d: `${line}V${y(0)}H${left}Z`, fill: "url(#fade)" }),
    svg("path", { d: line, class: "line" }),
    svg("text", { x: left, y: height - 6 }, tr("Start")),
    svg("text", { x: width - right, y: height - 6, "text-anchor": "end" }, tr("{n} tasks", { n: total })),
  );
  const end = svg("circle", { cx: x(points.length), cy: y(heights.at(-1)), r: 5, class: "dot" });
  const cross = svg("line", { y1: top, y2: y(0), class: "cross", visibility: "hidden" });
  const marker = svg("circle", { r: 5, class: "dot", visibility: "hidden" });
  // A small dot for every tick, while there is room for them.
  if (points.length <= 40) {
    points.forEach((_, i) => root.append(svg("circle", { cx: x(i + 1), cy: y(heights[i]), r: 3, class: `dot ${points[i].state}` })));
  }
  root.append(end, cross, marker);

  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  chart.append(root, tip);

  let active = points.length;
  const show = (i) => {
    active = Math.min(points.length, Math.max(1, i));
    const point = points[active - 1];
    cross.setAttribute("x1", x(active));
    cross.setAttribute("x2", x(active));
    marker.setAttribute("cx", x(active));
    marker.setAttribute("cy", y(heights[active - 1]));
    cross.setAttribute("visibility", "visible");
    marker.setAttribute("visibility", "visible");
    const when = document.createElement("strong");
    when.textContent = describe(point);
    tip.replaceChildren(when, point.task);
    tip.hidden = false;
    tip.style.left = `${Math.min(Math.max(x(active) - tip.offsetWidth / 2, 0), width - tip.offsetWidth)}px`;
  };
  const hide = () => {
    tip.hidden = true;
    cross.setAttribute("visibility", "hidden");
    marker.setAttribute("visibility", "hidden");
  };
  chart.onpointermove = (event) => {
    const offset = event.clientX - chart.getBoundingClientRect().left - left;
    const distance = (i) => Math.abs(x(i) - left - offset);
    show(points.reduce((best, _, i) => (distance(i + 1) <= distance(best) ? i + 1 : best), 1));
  };
  chart.onpointerleave = chart.onblur = hide;
  chart.onkeydown = (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    show(tip.hidden ? points.length : active + step);
  };
}
drawChart();
window.addEventListener("resize", drawChart);

// A plant that grows one leaf for every finished task, and blooms at the end.
const plant = document.getElementById("plant");
let leaves = countState("done");

// Each flower is drawn around the point 0,0, the top of the stem.
const ring = (count, shape, attributes) =>
  Array.from({ length: count }, (_, i) =>
    svg(shape, { ...attributes, transform: `rotate(${(i * 360) / count})` }),
  );
const FLOWERS = {
  sunflower: () => [
    ...ring(14, "ellipse", { cy: -14, rx: 4, ry: 10, fill: "#f5c23d" }),
    svg("circle", { r: 9, fill: "#7a4a26" }),
  ],
  tulip: () => [
    svg("path", { d: "M-13,-22L-5,-13L0,-24L5,-13L13,-22C17,-2 9,5 0,5C-9,5 -17,-2 -13,-22Z", fill: "#e8607a" }),
  ],
  rose: () => [
    ...ring(5, "circle", { cy: -8, r: 9, fill: "#c93a4b" }),
    svg("circle", { r: 9, fill: "#e0505f" }),
    svg("path", { d: "M-4,1C-5,-6 6,-7 5,0C4,5 -2,4 -1,0", fill: "none", stroke: "#8f2231", "stroke-width": 2 }),
  ],
  daisy: () => [
    ...ring(12, "ellipse", { cy: -12, rx: 3.5, ry: 9, fill: "#f4f4ee" }),
    svg("circle", { r: 6, fill: "#f0c05a" }),
  ],
  sakura: () => [
    ...ring(5, "path", { d: "M0,0C-13,-5 -11,-20 -4,-19L0,-15L4,-19C11,-20 13,-5 0,0Z", fill: "#f6adc6" }),
    svg("circle", { r: 4, fill: "#d9637f" }),
  ],
};

// The choice is remembered in this browser, separately for each plan.
const flowerKey = `flower:${location.pathname}`;
let flowerType = localStorage.getItem(flowerKey);
if (!FLOWERS[flowerType]) flowerType = "sunflower";
const flowerButtons = document.querySelectorAll("[data-flower]");
function markFlower() {
  flowerButtons.forEach((button) => button.setAttribute("aria-pressed", button.dataset.flower === flowerType));
}
flowerButtons.forEach((button) => {
  button.addEventListener("click", () => {
    flowerType = button.dataset.flower;
    localStorage.setItem(flowerKey, flowerType);
    markFlower();
    drawPlant();
  });
});
markFlower();

function drawPlant() {
  if (!plant) return;
  const done = countState("done"), total = Number(plant.dataset.total);
  const share = total ? done / total : 0;
  const words =
    done === 0 ? tr("Tick a task to sprout your first leaf.")
    : done === total ? tr("In full bloom. You finished the plan!")
    : tr("Leaves grown: {done}. {left} to go until it blooms.", { done, left: total - done });
  document.getElementById("plant-words").textContent = words;
  plant.setAttribute("aria-label", words);

  const soil = 150, height = 18 + share * 100, tip = soil - height;
  // The stem sways gently; this is how far it leans at a given height.
  const bend = (rise) => 120 + Math.sin((rise / 118) * Math.PI * 1.6) * 9;
  const root = svg("svg", { viewBox: "0 0 240 190", width: "100%", height: 190 });

  const stem = [];
  for (let rise = 0; rise <= height; rise += 3) stem.push(`${bend(rise)},${soil - rise}`);
  stem.push(`${bend(height)},${tip}`);
  root.append(svg("polyline", { points: stem.join(" "), class: "stem" }));

  const size = Math.max(0.45, Math.min(1.1, 9 / Math.sqrt(total * 2 || 1)));
  for (let i = 0; i < done; i++) {
    const rise = ((i + 0.7) / (done + 0.4)) * height;
    const side = i % 2 ? -1 : 1;
    const place = svg("g", {
      transform: `translate(${bend(rise)},${soil - rise}) scale(${side * size},${size}) rotate(${-22 - ((i * 7) % 16)})`,
    });
    const leaf = svg("path", { d: "M0,0C8,-14 26,-14 36,-2C26,9 8,10 0,0Z", class: i % 3 ? "leaf" : "leaf light" });
    if (i >= leaves) leaf.classList.add("sprout");
    place.append(leaf);
    root.append(place);
  }

  // A bud first; from the first tick the flower opens wider as you go.
  if (done) {
    const flower = svg("g", {
      transform: `translate(${bend(height)},${tip}) scale(${done === total ? 1.15 : 0.4 + share * 0.5})`,
    });
    flower.append(...FLOWERS[flowerType]());
    root.append(flower);
  } else {
    root.append(svg("circle", { cx: bend(height), cy: tip, r: 4, class: "bud" }));
  }

  root.append(
    svg("path", { d: "M90,150H150L142,184H98Z", class: "pot" }),
    svg("rect", { x: 85, y: 145, width: 70, height: 10, rx: 3, class: "rim" }),
  );
  plant.replaceChildren(root);
  leaves = done;
}
drawPlant();

// Tick a task: save it, then refresh the progress bar, chart and streak.
document.querySelectorAll("[data-toggle]").forEach((box) => {
  box.addEventListener("change", async () => {
    const error = document.getElementById("toggle-error");
    error.hidden = true;
    box.disabled = true;
    try {
      const response = await fetch(box.dataset.toggle, {
        method: "POST",
        headers: { "X-CSRFToken": box.closest("[data-csrf]").dataset.csrf },
        body: new URLSearchParams({ done: box.checked }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      document.getElementById("percent").textContent = `${data.percent}%`;
      document.getElementById("done").textContent = tr("{done} of {total} tasks", data);
      document.getElementById("streak").textContent = data.streak;
      document.getElementById("progress").value = data.percent;
      box.closest(".day").classList.toggle("is-done", data.day_done);
      points = data.history;
      drawChart();
      drawPlant();
    } catch {
      box.checked = !box.checked;
      error.textContent = tr("That didn't save. Check the server is running and try again.");
      error.hidden = false;
    } finally {
      box.disabled = false;
      box.focus();
    }
  });
});

// With a YouTube key, one chosen lesson plays right under the task.
document.querySelectorAll("[data-video]").forEach((link) => {
  link.addEventListener("click", async (event) => {
    if (!link.dataset.video) return; // Loading failed before: follow the link.
    event.preventDefault();
    const item = link.closest("li");
    const open = item.querySelector(".lesson-box");
    if (open) return open.remove();
    if (link.dataset.busy) return;
    link.dataset.busy = "yes";
    item.querySelector(".lesson-error")?.remove();
    try {
      const response = await fetch(link.dataset.video, {
        method: "POST",
        headers: { "X-CSRFToken": link.closest("[data-csrf]").dataset.csrf },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const player = document.createElement("iframe");
      player.className = "lesson";
      player.title = link.textContent.trim();
      player.allow = "fullscreen; encrypted-media; picture-in-picture";
      player.allowFullscreen = true;
      // YouTube refuses to play without knowing which site is showing it.
      player.referrerPolicy = "strict-origin-when-cross-origin";
      player.src = `https://www.youtube-nocookie.com/embed/${data.id}?rel=0`;
      // Some videos still refuse to play here, so always offer a way out.
      const away = document.createElement("a");
      away.href = `https://www.youtube.com/watch?v=${data.id}`;
      away.target = "_blank";
      away.rel = "noopener noreferrer";
      away.textContent = tr("Not playing? Open it on YouTube");
      const box = document.createElement("div");
      box.className = "lesson-box";
      box.append(player, away);
      item.append(box);
    } catch (error) {
      delete link.dataset.video;
      const line = document.createElement("p");
      line.className = "lesson-error muted";
      line.textContent = error.message || tr("Couldn't load the video. Click again to search on YouTube.");
      item.append(line);
    } finally {
      delete link.dataset.busy;
    }
  });
});

const make = (tag, props = {}, ...children) => {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children);
  return element;
};

// A short story about the day, then its words as flashcards.
document.querySelectorAll(".day-story").forEach((panel) => {
  const start = panel.querySelector("button");
  const note = make("p", { className: "muted" });
  note.setAttribute("role", "status");
  panel.append(note);

  // Tabs or line breaks inside a word would break the columns Anki reads.
  const clean = (text) => text.replace(/\s+/g, " ").trim();

  const draw = ({ title, text, cards }) => {
    const deck = make("div", { className: "flashcard" });
    let queue = [...cards];
    const button = (label, action, className = "secondary") =>
      make("button", { type: "button", className, onclick: action }, label);
    const show = (turned) => {
      if (!queue.length) {
        const again = button(tr("Start again"), () => { queue = [...cards]; show(false); });
        deck.replaceChildren(make("p", {}, tr("All cards learned. Well done!")), again);
        return;
      }
      const card = queue[0];
      const parts = [
        make("p", { className: "muted" }, tr("Cards left: {n}", { n: queue.length })),
        make("p", { className: "card-word", dir: "auto" }, card.word),
      ];
      if (turned) {
        parts.push(
          make("p", { dir: "auto" }, card.meaning),
          // "Again" puts the card at the back, so you see it once more.
          button(tr("Again"), () => { queue.push(queue.shift()); show(false); }),
          button(tr("Got it"), () => { queue.shift(); show(false); }, "primary"),
        );
      } else {
        parts.push(button(tr("Show meaning"), () => show(true), "primary"));
      }
      deck.replaceChildren(...parts);
      deck.querySelector("button").focus({ preventScroll: true });
    };

    const file = cards.map((c) => `${clean(c.word)}\t${clean(c.meaning)}`).join("\n");
    const download = make("a", {
      href: URL.createObjectURL(new Blob([file], { type: "text/plain;charset=utf-8" })),
      download: "flashcards.txt",
    }, tr("Download for Anki"));
    panel.replaceChildren(
      make("h3", { dir: "auto" }, title),
      make("p", { className: "story-text", dir: "auto" }, text),
      deck,
      download,
    );
    show(false);
    // Opening the story should not jump past it to the first card.
    document.activeElement.blur();
  };

  start.addEventListener("click", async () => {
    start.disabled = true;
    note.textContent = tr("Thinking…");
    try {
      const response = await fetch(panel.dataset.url, {
        method: "POST",
        headers: { "X-CSRFToken": panel.closest("[data-csrf]").dataset.csrf },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      draw(data);
    } catch (error) {
      note.textContent = error.message || tr("That didn't send. Please try again.");
      start.disabled = false;
    }
  });
});

// End of day: explain the words, the AI checks them, then practise.
document.querySelectorAll(".day-check").forEach((panel) => {
  const note = make("p", { className: "muted" });
  note.setAttribute("role", "status");
  panel.append(note);

  const ask = async (data) => {
    const response = await fetch(panel.dataset.url, {
      method: "POST",
      headers: { "X-CSRFToken": panel.closest("[data-csrf]").dataset.csrf },
      body: data,
    });
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.error);
    return answer;
  };

  const draw = ({ words, results, practice }) => {
    const form = make("form");
    form.append(make("p", {}, tr("Explain each word in your own words.")));
    words.forEach((word, i) => {
      const result = results[i];
      const box = make("textarea", { name: "answer", rows: 2, maxLength: 600, required: true });
      box.value = result?.answer ?? "";
      form.append(make("label", {}, make("strong", {}, word), box));
      if (result) {
        form.append(make("p", { className: result.correct ? "right" : "wrong" },
          `${result.correct ? "✅" : "❌"} ${result.feedback}`));
      }
    });
    const send = make("button", { className: "primary" }, tr("Check my answers"));
    if (!practice.length) form.append(send);
    else form.querySelectorAll("textarea").forEach((box) => (box.readOnly = true));

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      send.disabled = true;
      note.textContent = tr("Checking…");
      try {
        draw(await ask(new URLSearchParams(new FormData(form))));
        note.textContent = "";
      } catch (error) {
        note.textContent = error.message || tr("That didn't send. Please try again.");
        send.disabled = false;
      }
    });

    const parts = [form];
    if (practice.length) {
      const list = make("ol");
      practice.forEach((item, i) => {
        const box = make("input", { type: "checkbox", checked: item.done, autocomplete: "off" });
        box.addEventListener("change", async () => {
          try {
            await ask(new URLSearchParams({ practice: i, done: box.checked }));
            note.textContent = "";
          } catch {
            box.checked = !box.checked;
            note.textContent = tr("That didn't save. Check the server is running and try again.");
          }
        });
        list.append(make("li", {}, make("label", { className: "task" }, box, make("span", {}, item.task))));
      });
      parts.push(make("p", {}, make("strong", {}, tr("Your practice tasks"))), list);
    }
    panel.replaceChildren(...parts, note);
  };

  const start = panel.querySelector("button");
  start.addEventListener("click", async () => {
    start.disabled = true;
    note.textContent = tr("Thinking…");
    try {
      draw(await ask(new URLSearchParams()));
      note.textContent = "";
    } catch (error) {
      note.textContent = error.message || tr("That didn't send. Please try again.");
      start.disabled = false;
    }
  });
});

// Tutor chat. The conversation stays in this tab, so a reload keeps it.
const tutor = document.getElementById("tutor");
if (tutor) {
  const opener = document.getElementById("tutor-open");
  const log = document.getElementById("tutor-log");
  const form = document.getElementById("tutor-form");
  const input = document.getElementById("tutor-input");
  const send = form.querySelector("button");
  const key = `tutor:${location.pathname}`;
  const history = JSON.parse(sessionStorage.getItem(key) ?? "[]");

  const bubble = (text, who) => {
    const line = document.createElement("p");
    line.className = `bubble ${who}`;
    line.textContent = text;
    log.append(line);
    log.scrollTop = log.scrollHeight;
    return line;
  };
  history.forEach((m) => bubble(m.text, m.role === "user" ? "you-said" : "tutor-said"));

  const show = (open) => {
    tutor.hidden = !open;
    opener.hidden = open;
    opener.setAttribute("aria-expanded", open);
    (open ? input : opener).focus();
    log.scrollTop = log.scrollHeight;
  };
  opener.addEventListener("click", () => show(true));
  document.getElementById("tutor-close").addEventListener("click", () => show(false));
  tutor.addEventListener("keydown", (event) => event.key === "Escape" && show(false));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || send.disabled) return;
    input.value = "";
    send.disabled = true;
    const asked = bubble(text, "you-said");
    const waiting = bubble(tr("Thinking…"), "tutor-said muted");
    try {
      const response = await fetch(tutor.dataset.url, {
        method: "POST",
        headers: { "X-CSRFToken": document.querySelector("[data-csrf]").dataset.csrf },
        body: new URLSearchParams({
          messages: JSON.stringify([...history, { role: "user", text }]),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      history.push({ role: "user", text }, { role: "tutor", text: data.answer });
      sessionStorage.setItem(key, JSON.stringify(history));
      waiting.textContent = data.answer;
      waiting.classList.remove("muted");
    } catch (error) {
      // Put the question back so it can be sent again.
      asked.remove();
      waiting.textContent = error.message || tr("That didn't send. Please try again.");
      input.value = text;
    } finally {
      send.disabled = false;
      log.scrollTop = log.scrollHeight;
    }
  });
}
