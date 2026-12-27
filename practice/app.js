"use strict";

const app = document.getElementById("app");
const messageBox = document.getElementById("message");
const token = document.querySelector('meta[name="practice-token"]').content;
const NEXT_AFTER_RIGHT = 650;
const LONGEST = { word: 12000, sentence: 27000 };      // milliseconds of recording
const visit = crypto.randomUUID();

let overview = null;
let keys = {};
let player = null;
let active = 0;          // milliseconds of real use, for the study log
let lastTouch = 0;
let timeLater = null;    // the next try to report the minutes, when the last one failed
let inLesson = false;    // the tutor counts the time of a lesson, so the page must not count it again

// ---------------------------------------------------------------- small tools

function make(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(options)) {
    if (name === "onclick") node.addEventListener("click", value);
    else if (name === "text") node.textContent = value;
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value != null) node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child != null));
  return node;
}

function wordNode(text) {
  const node = make("span", { class: "word", lang: overview.code, text });
  node.style.setProperty("--letters", Math.max(1, [...text].length));
  return node;
}

function show(...nodes) {
  app.replaceChildren(...nodes);
  window.scrollTo(0, 0);
}

function say(text) {
  messageBox.textContent = text;
  messageBox.hidden = !text;
  clearTimeout(say.timer);
  if (text) say.timer = setTimeout(() => { messageBox.hidden = true; }, 6000);
}

async function api(path, options = {}) {
  let reply;
  try {
    reply = await fetch(path, { ...options, headers: { "X-Practice": token, ...options.headers } });
  } catch {
    throw new Error("The trainer is not running any more. Start it again and reload this page.");
  }
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

function post(path, value) {
  return api(path, { method: "POST", body: JSON.stringify(value), headers: { "Content-Type": "application/json" } });
}

function hush() {
  if (player) player.pause();
  window.speechSynthesis?.cancel();
}

function play(source, speed = 1) {
  hush();
  if (!source) return Promise.resolve();
  player = new Audio(source);
  player.playbackRate = speed;
  // Stopping a sound that is still starting also rejects, and that is not a problem.
  return player.play().catch((error) => {
    if (error.name === "NotAllowedError") say("The browser blocked the sound. Press Space to play it.");
    else if (error.name !== "AbortError") say("This sound could not be played.");
  });
}

/** Chrome fills its list of voices a moment after the page has loaded. */
async function browserVoices() {
  const speech = window.speechSynthesis;
  if (!speech) return [];
  if (!speech.getVoices().length) {
    await new Promise((resolve) => {
      speech.addEventListener("voiceschanged", resolve, { once: true });
      setTimeout(resolve, 1500);
    });
  }
  return speech.getVoices();
}

/** A lesson sentence without a recording: use the browser's own voice for the language, if it has one. */
async function readAloud(text, second, speed) {
  hush();
  const voices = (await browserVoices()).filter((v) => v.lang.replace("_", "-") === overview.locale);
  if (!voices.length) {
    say(`This browser has no ${overview.language} voice. Add an Azure key, or install the voice in Windows settings.`);
    return;
  }
  const spoken = new SpeechSynthesisUtterance(text);
  spoken.voice = voices[second ? voices.length - 1 : 0];
  spoken.lang = overview.locale;
  spoken.rate = speed;
  window.speechSynthesis.speak(spoken);
}

const clip = (name) => name && `/clip/${name}`;
const percent = (value) => `${Math.round(value * 100)}%`;

// ------------------------------------------------------------- time and keys

function touch() {
  const now = Date.now();
  if (!inLesson && lastTouch && now - lastTouch < 60000) active += now - lastTouch;
  lastTouch = now;
}

/** Reports the whole visit so far, so sending it twice counts once. The program keeps the minutes until they are saved. */
function sendTime(tries = 5) {
  clearTimeout(timeLater);
  fetch("/api/time", { method: "POST", keepalive: true, headers: { "X-Practice": token, "Content-Type": "application/json" },
    body: JSON.stringify({ visit, minutes: active / 60000 }) })
    .then((reply) => { if (!reply.ok) throw new Error(`answer ${reply.status}`); })
    .catch(() => {
      if (tries > 1) timeLater = setTimeout(() => sendTime(tries - 1), 3000);
      else say("Your minutes could not be saved. Tell the tutor how long you practised.");
    });
}

document.addEventListener("keydown", (event) => {
  touch();
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const action = keys[event.key.toLowerCase()];
  if (!action) return;
  // Enter and Space on a focused button already mean "press this button".
  if (["Enter", " "].includes(event.key) && event.target.closest("button") && !event.target.closest(".field")) return;
  event.preventDefault();
  if (!event.repeat) action();
});
document.addEventListener("pointerdown", touch);
document.addEventListener("visibilitychange", () => { if (document.hidden) sendTime(); });

// -------------------------------------------------------------------- the path

const STAGES = {
  new: () => "not started",
  training: (set) => (set.last_check >= set.exit && set.weak_pairs.length ? `${set.weak_pairs.join(", ")} still mixed up`
    : `${percent(set.last_check)} of ${percent(set.exit)}`),
  passed: (set) => `passed with ${percent(set.last_check)}`,
  aside: (set) => `set aside at ${percent(set.last_check)}`,
};

function home() {
  inLesson = false;
  const next = overview.sets.find((set) => set.id === overview.next);
  keys = next ? { enter: () => begin(next, overview.mode) } : {};
  const intro = next
    ? [make("h1", { text: next.title }),
       make("p", { text: overview.mode === "check"
         ? (next.stage === "new"
           ? "Start with a short check, so training can begin from what you already hear. It gives no feedback until the end."
           : "Time for a check with words you have not trained. It gives no feedback until the end.")
         : `Training. Your last check was ${percent(next.last_check)}, and ${percent(next.exit)} finishes this set${next.weak_pairs.length ? ` once ${next.weak_pairs.join(" and ")} are clear too` : ""}.` }),
       make("div", { class: "actions" },
         make("button", { class: "main", text: overview.mode === "check" ? "Start the check" : "Start training",
           onclick: () => begin(next, overview.mode) }),
         make("button", { text: "Say these words", onclick: () => speak(next) }))]
    : [make("h1", { text: "Every set is done" }),
       make("p", { text: "Passed sets come back for a check once a month." })];
  const lesson = overview.lesson
    ? make("p", {}, `From your lesson: ${overview.lesson}. `, make("button", { text: "Listen and say", onclick: lessonLines }))
    : null;
  const list = make("ol", { class: "path" }, ...overview.sets.map((set) => make("li", {},
    make("span", { text: set.title }),
    make("span", { class: `state ${set.stage}`, text: STAGES[set.stage](set) }),
    make("button", { text: "Open", "aria-label": `Open ${set.title}`, onclick: () => about(set) }))));
  show(make("div", { class: "page" }, ...intro, lesson, make("h2", { text: `Your ${overview.language} sound path` }), list));
  app.focus();
}

function about(set) {
  say("");
  keys = { escape: home };
  show(make("div", { class: "page" },
    make("h1", { text: set.title }),
    ...set.explain.map((text) => make("p", { text })),
    make("div", { class: "actions" },
      // The first check shows what the learner hears before any training, so it has to come first.
      set.stage === "new" ? null : make("button", { class: "main", text: "Train", onclick: () => begin(set, "drill") }),
      make("button", { class: set.stage === "new" && "main", text: "Check", onclick: () => begin(set, "check") }),
      make("button", { text: "Say these words", onclick: () => speak(set) }),
      make("button", { text: "Back", onclick: home }))));
}

async function begin(set, mode) {
  say("");
  try {
    const quiz = await api(`/api/quiz?set=${encodeURIComponent(set.id)}&mode=${mode}`);
    if (quiz.missing) {
      say("The recordings are not here yet. Ask the tutor to run: python tools/audio.py words");
      return;
    }
    if (mode === "drill" && set.rounds === 0) explainFirst(set, quiz);
    else drill(set, quiz);
  } catch (error) { say(error.message); }
}

function explainFirst(set, quiz) {
  const start = () => drill(set, quiz);
  keys = { enter: start, escape: home };
  show(make("div", { class: "page" }, make("h1", { text: set.title }),
    ...set.explain.map((text) => make("p", { text })),
    make("div", { class: "actions" }, make("button", { class: "main", text: "Start training", onclick: start }))));
  app.focus();
}

// ------------------------------------------------------------------- the drill

function drill(set, quiz) {
  const checking = quiz.mode === "check";
  const rule = quiz.kind === "rule";
  const byChoice = {};
  const byPair = {};      // only checks compare the sounds two at a time
  const confused = {};
  const started = active;
  let index = 0;
  let right = 0;
  let over = false;        // finished or stopped: nothing may restart or save this round again

  function finish() {
    if (over) return;
    over = true;
    save({ round: crypto.randomUUID(), set: set.id, mode: quiz.mode, trials: quiz.trials.length, correct: right,
      by_choice: byChoice, by_pair: byPair, confused, minutes: Math.min(120, (active - started) / 60000) });
  }

  function save(result) {
    keys = {};
    show(make("div", { class: "page" }, make("p", { text: "Saving…" })));   // no button may act on this round now
    post("/api/result", result).then((data) => {
      overview = data;
      sendTime();
      say("");
      summary(set.id, quiz.mode, right / quiz.trials.length, confused);
    }).catch((error) => {
      const again = () => save(result);
      keys = { enter: again };
      show(make("div", { class: "page" },
        make("h1", { text: "This round is not saved yet" }),
        make("p", { text: `${error.message} You had ${right} of ${quiz.trials.length} right.` }),
        make("div", { class: "actions" }, make("button", { class: "main", text: "Save again", onclick: again }),
          make("button", { text: "Go on without saving", onclick: home }))));
      app.focus();
    });
  }

  function trial() {
    if (index >= quiz.trials.length) { finish(); return; }
    const now = quiz.trials[index];
    let answered = false;
    const again = () => play(clip(now.clip));

    const fields = make("div", { class: "fields" });
    const buttons = now.options.map((option, place) => {
      const button = make("button", { class: "field", onclick: () => (answered ? hear(place) : answer(place)) },
        wordNode(option), make("kbd", { text: String(place + 1) }));
      fields.append(button);
      return button;
    });
    const line = make("div", { class: "ask", "aria-live": "polite" },
      rule ? make("span", { class: "seen", lang: overview.code, text: now.word }) : null,
      make("p", { text: quiz.ask }),
      rule ? null : make("button", { onclick: again }, "Play again ", make("kbd", { text: "Space" })));

    function hear(place) {
      play(clip(rule ? now.clip : now.hear[place]));
    }

    function answer(place) {
      if (answered) return;
      answered = true;
      const chosen = now.options[place];
      const good = chosen === now.answer;
      const tally = byChoice[now.choice] ||= [0, 0];
      tally[1] += 1;
      const pair = now.pair ? (byPair[now.pair] ||= [0, 0]) : [0, 0];
      pair[1] += 1;
      if (good) { right += 1; tally[0] += 1; pair[0] += 1; }
      else {
        const slip = `${now.answer} heard as ${chosen}`;
        confused[slip] = (confused[slip] || 0) + 1;
      }
      const next = () => { if (!over) { index += 1; trial(); } };
      if (checking) { next(); return; }

      fields.classList.add("answered");
      buttons.forEach((button, i) => {
        button.classList.add(now.options[i] === now.answer ? "answer" : "other");
        if (i === place && !good) button.classList.add("chosen-wrong");
      });
      if (rule) again();
      if (good && !rule) {
        keys = { escape: leave };
        line.replaceChildren(make("p", { class: "verdict-right", text: "Right" }));
        setTimeout(next, NEXT_AFTER_RIGHT);
        return;
      }
      line.replaceChildren(
        make("p", { class: good ? "verdict-right" : "verdict-wrong", text: good ? "Right" : `It was ${now.answer}` }),
        rule ? null : make("p", { text: "Click a word, or press its number, to compare them." }),
        make("button", { class: "main", onclick: next }, "Next ", make("kbd", { text: "Enter" })));
      keys = { enter: next, " ": again, escape: leave };
      buttons.forEach((_, i) => { keys[String(i + 1)] = () => hear(i); });
      if (!good && !rule) again();
    }

    keys = rule ? { escape: leave } : { " ": again, escape: leave };   // in a rule set the recording is the answer
    buttons.forEach((_, i) => { keys[String(i + 1)] = () => answer(i); });
    show(make("div", { class: "drill" },
      make("div", { class: "bar" },
        make("span", { text: `${set.title}: ${checking ? "check" : "training"}` }),
        make("span", { text: `${index + 1} of ${quiz.trials.length}` }),
        make("button", { text: "Stop", onclick: leave })),
      line, fields));
    app.focus();
    if (!rule) again();
  }

  function leave() {
    over = true;
    hush();
    say("Stopped. This round was not saved.");
    home();
  }

  trial();
}

function summary(id, mode, rate, confused) {
  const set = overview.sets.find((item) => item.id === id);
  const worst = Object.entries(confused).sort((a, b) => b[1] - a[1]).slice(0, 3);
  const reached = set.stage === "passed";
  const text = set.stage === "aside"
    ? `This set is put aside for now. It often gets easier once you hear more ${overview.language}. You can still open it.`
    : mode === "check" ? (reached ? "That finishes this set. It comes back for a check in a month."
       : rate >= set.exit ? `The total is high enough, but you still mix up ${set.weak_pairs.join(" and ")}. Training goes on until every pair is clear.`
         : `This set is finished at ${percent(set.exit)}. Training starts from here.`)
    : "Saved. A check with new words comes after every two training rounds.";
  keys = { enter: home, escape: home };
  show(make("div", { class: "page" },
    make("p", { class: "score", text: percent(rate) }),
    make("p", { text }),
    worst.length ? make("p", { text: `Hardest for you: ${worst.map(([pair, count]) => `${pair} (${count} times)`).join(", ")}.` }) : null,
    make("div", { class: "actions" },
      make("button", { class: "main", text: "Continue", onclick: home }),
      make("button", { text: "Say these words", onclick: () => speak(set) }))));
  app.focus();
}

// -------------------------------------------------------------------- saying it

async function speak(set) {
  try { sayAll(set.title, await api(`/api/say?set=${encodeURIComponent(set.id)}`), false); }
  catch (error) { say(error.message); }
}

/** Sentences from the lesson. The text stays hidden until the learner has listened. */
async function lessonLines() {
  try {
    const lines = await api("/api/lesson");
    if (lines.length) sayAll(overview.lesson, lines, true);
  } catch (error) { say(error.message); }
}

function sayAll(title, words, sentences) {
  say("");
  inLesson = sentences;
  let index = 0;
  let quit = () => {};     // stops the recorder of the word on the screen

  function one() {
    const now = words[index];
    let hidden = sentences;
    let mine = null;          // { url, wav }
    let recorder = null;
    let starting = false;
    let gone = false;
    let take = 0;             // counts the recordings, so that a late score is never shown for the next one
    quit = () => { gone = true; recorder?.stop(); };
    const model = (speed = 1) => (now.clip || !sentences ? play(clip(now.clip), speed)
      : readAloud(now.word, now.voice === 2, speed));
    const own = () => mine && !recorder && !starting && play(mine.url);

    const record = make("button", { class: "main", onclick: toggle });
    const listenOwn = make("button", { disabled: true, onclick: own }, "Play mine ", make("kbd", { text: "M" }));
    const score = overview.scoring
      ? make("button", { disabled: true, onclick: send }, "Score ", make("kbd", { text: "S" })) : null;
    const verdict = make("p", { "aria-live": "polite" });
    const text = make("div", { class: "shown", "aria-live": "polite" });
    const reveal = sentences
      ? make("button", { onclick: () => { hidden = !hidden; draw(); } }, "Show text ", make("kbd", { text: "T" })) : null;

    function draw() {
      if (reveal) reveal.firstChild.textContent = hidden ? "Show text " : "Hide text ";
      text.replaceChildren(hidden ? make("p", { text: "Listen first. What do you understand?" }) : wordNode(now.word),
        ...(!hidden && now.meaning ? [make("p", { text: now.meaning })] : []));
    }

    /** The last recording can be played and scored only while no new one is being made. */
    function ready() {
      const busy = !mine || Boolean(recorder) || starting;
      listenOwn.disabled = busy;
      if (score) score.disabled = busy;
    }

    function label(on) {
      record.replaceChildren(on ? "Stop " : "Record ", make("kbd", { text: "R" }));
      record.classList.toggle("recording", on);
    }

    async function toggle() {
      if (recorder) { recorder.stop(); return; }
      if (starting) return;
      starting = true;
      take += 1;
      ready();
      verdict.textContent = "";
      hush();
      try {
        recorder = await startRecording(sentences ? LONGEST.sentence : LONGEST.word);
      } catch {
        if (!gone) say("The microphone is blocked. Allow it for this page in the browser's address bar.");
        return;
      } finally { starting = false; ready(); }
      if (gone) { recorder.stop(); return; }
      label(true);
      const taken = await recorder.done;
      recorder = null;
      if (gone) return;
      label(false);
      ready();
      if (!taken) { say("Nothing was recorded. Try again a little closer to the microphone."); return; }
      if (mine) URL.revokeObjectURL(mine.url);
      mine = taken;
      ready();
      own();
    }

    async function send() {
      if (!mine || score.disabled) return;
      const scored = take;
      score.disabled = true;
      verdict.textContent = "Scoring…";
      try {
        const result = await api(`/api/score?word=${encodeURIComponent(now.word)}`,
          { method: "POST", body: mine.wav, headers: { "Content-Type": "audio/wav" } });
        if (scored !== take) return;
        const heard = result.heard ? ` It heard “${result.heard}”.` : " It heard nothing it knew.";
        const said = result.understood == null ? "" : result.understood ? "Understood." : "Not understood.";
        verdict.textContent = (said + heard).trim()
          + (result.unclear?.length ? ` Least clear: ${result.unclear.join(", ")}.` : "")
          + (result.accuracy != null ? ` Accuracy ${Math.round(result.accuracy)} of 100.` : "");
      } catch (error) { if (scored === take) verdict.textContent = error.message; }
      if (scored === take) ready();
    }

    const move = (step) => () => {
      quit();
      hush();
      index = (index + step + words.length) % words.length;
      one();
    };
    label(false);
    draw();
    keys = { " ": () => model(), l: () => model(0.75), t: () => reveal?.click(), r: toggle, m: own, s: () => score && send(), enter: move(1),
      arrowright: move(1), arrowleft: move(-1), escape: leave };

    show(make("div", { class: sentences ? "page say sentence" : "page say" },
      make("p", { text: `${title}, ${index + 1} of ${words.length}` }),
      text,
      make("div", { class: "actions" },
        make("button", { disabled: !now.clip && !sentences, onclick: () => model() }, "Listen ", make("kbd", { text: "Space" })),
        make("button", { disabled: !now.clip && !sentences, onclick: () => model(0.75) }, "Slower ", make("kbd", { text: "L" })),
        reveal, record, listenOwn, score,
        make("button", { onclick: move(1) }, "Next ", make("kbd", { text: "Enter" }))),
      verdict,
      make("p", { text: overview.scoring
        ? "Listen, record, compare. Your recording leaves this computer only when you press Score."
        : "Listen, record, compare. Your recording never leaves this page." }),
      make("div", { class: "actions" }, make("button", { text: "Back", onclick: leave }))));
    app.focus();
    model();
  }

  function leave() {
    quit();
    hush();
    sendTime();
    home();
  }

  one();
}

async function startRecording(longest) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
  const recorder = new MediaRecorder(stream);
  const parts = [];
  recorder.ondataavailable = (event) => parts.push(event.data);
  const done = new Promise((resolve) => {
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      clearTimeout(limit);
      try { resolve(await toWav(new Blob(parts))); } catch { resolve(null); }
    };
  });
  recorder.start();
  const limit = setTimeout(() => {
    if (recorder.state !== "recording") return;
    recorder.stop();
    say("The recording stopped at the time limit.");
  }, longest);
  return { done, stop: () => recorder.state === "recording" && recorder.stop() };
}

/** 16 kHz mono WAV, the only format the scoring service takes from us. */
async function toWav(blob) {
  const rate = 16000;
  const context = new AudioContext();
  const sound = await context.decodeAudioData(await blob.arrayBuffer());
  await context.close();
  if (sound.duration < 0.2) return null;
  const offline = new OfflineAudioContext(1, Math.ceil(sound.duration * rate), rate);
  const source = offline.createBufferSource();
  source.buffer = sound;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const write = (at, text) => [...text].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
  write(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); write(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  write(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((value, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, value)) * 32767, true));
  const wav = new Blob([view.buffer], { type: "audio/wav" });
  return { wav, url: URL.createObjectURL(wav) };
}

window.speechSynthesis?.getVoices();
api("/api/overview").then((data) => { overview = data; document.title = `${data.language} sound trainer`; home();
  if (location.hash === "#lesson" && data.lesson) lessonLines(); })
  .catch((error) => { app.replaceChildren(make("p", { class: "plain", text: error.message })); });
