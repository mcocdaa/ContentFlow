"use strict";

const takes = {
  a: { label: "A · 鱼丸", shot: "鱼丸", poster: "media/fish.jpg", audio: "media/fish.wav", line: "这颗归我，汤你们分。" },
  b: { label: "B · 小票", shot: "小票", poster: "media/receipt.jpg", audio: "media/receipt.wav", line: "谁把一颗鱼丸报了三次？" }
};
const drafts = {
  a: { line: takes.a.line, delay: 0, wav: null },
  b: { line: takes.b.line, delay: 0, wav: null }
};
const clip = document.querySelector("#clip");
const controls = document.querySelector("#controls");
const line = document.querySelector("#line");
const voice = document.querySelector("#voice");
const voiceStatus = document.querySelector("#voice-status");
const wave = document.querySelector("#wave");
const waveNote = document.querySelector("#wave-note");
const subtitle = document.querySelector("#subtitle");
const state = document.querySelector("#play-state");
const stop = document.querySelector("#stop");
const play = document.querySelector("#play");
const durationText = document.querySelector("#time");
const elapsed = document.querySelector("#elapsed");
const audition = new Audio();
audition.preload = "auto";
audition.src = takes.a.audio;

let take = "a";
let wantsVoice = true;
let run = null;
let nextFrame = 0;

function localVoice() {
  const voices = window.speechSynthesis?.getVoices() ?? [];
  const chinese = voices.filter(item => item.localService && /^(zh|cmn)(-|_|$)/i.test(item.lang));
  return chinese.find(item => /CN|Hans/i.test(item.lang)) ?? chinese[0];
}

function deliveryMode() {
  if (line.value.trim() === takes[take].line) return "recorded";
  if (drafts[take].wav && drafts[take].line.trim() === line.value.trim()) return "imported";
  return localVoice() ? "system" : "captions";
}

function updateVoiceControl() {
  const mode = deliveryMode();
  voice.disabled = mode === "captions";
  voice.checked = wantsVoice && !voice.disabled;
  if (voice.disabled) voiceStatus.textContent = "字幕模式 · 本机暂无中文朗读声线";
  else if (!voice.checked) voiceStatus.textContent = "仅显示字幕 · 勾选恢复语音";
  else if (mode === "imported") voiceStatus.textContent = "播放这句的本地配音";
  else voiceStatus.textContent = mode === "recorded" ? "播放示范配音" : "本机中文朗读";
}

function updateForm() {
  const text = line.value.trim();
  play.disabled = text.length === 0;
  document.querySelector("#import-wave").hidden = !text || text === takes[take].line;
  document.querySelector("#wave-label").textContent = drafts[take].wav ? "更换这句的 WAV" : "附上这句的本地 WAV";
  waveNote.textContent = drafts[take].wav ? "已绑定当前台词，修改文字后需重新选择。" : "";
  document.querySelector("#author").textContent = text === takes[take].line ? "工作室示范台词" : "现场输入";
  updateVoiceControl();
}

function paintTime() {
  const t = clip.currentTime || 0;
  durationText.textContent = t.toFixed(1);
  elapsed.style.width = Math.min(100, t / (clip.duration || 5) * 100) + "%";
}

function resetPlayback() {
  const previous = run;
  run = null;
  cancelAnimationFrame(nextFrame);
  clip.pause();
  audition.pause();
  audition.onended = null;
  audition.onerror = null;
  if (audition.readyState) audition.currentTime = 0;
  if (previous?.objectUrl) URL.revokeObjectURL(previous.objectUrl);
  window.speechSynthesis?.cancel();
  if (clip.readyState) clip.currentTime = 0;
  subtitle.hidden = true;
  stop.disabled = true;
  play.textContent = "▶ 播放这一版";
  state.textContent = "等待播放";
  paintTime();
}

function finishIfReady(current) {
  if (run !== current || !clip.ended) return;
  cancelAnimationFrame(nextFrame);
  if (current.speaking) {
    state.textContent = "镜头已结束，台词朗读中";
    return;
  }
  state.textContent = current.fallback ? "播放结束 · 本次为字幕演示" : "播放结束";
  stop.disabled = true;
  if (current.objectUrl) URL.revokeObjectURL(current.objectUrl);
  run = null;
}

function say(current) {
  if (current.mode === "captions") return;
  current.speaking = true;
  function done(failed) {
    if (run !== current) return;
    current.speaking = false;
    if (failed) {
      current.fallback = true;
      state.textContent = "语音未能播放，继续显示字幕";
    }
    finishIfReady(current);
  }
  if (current.mode === "recorded" || current.mode === "imported") {
    audition.onended = () => done(false);
    audition.onerror = () => done(true);
    audition.currentTime = 0;
    audition.play().catch(() => done(true));
  } else {
    try {
      const speech = new SpeechSynthesisUtterance(current.line);
      speech.voice = current.voice;
      speech.lang = current.voice.lang;
      speech.onend = () => done(false);
      speech.onerror = () => done(true);
      current.speech = speech;
      window.speechSynthesis.speak(speech);
    } catch {
      done(true);
    }
  }
}

function tick() {
  const current = run;
  if (!current) return;
  paintTime();
  if (!current.entered && clip.currentTime >= current.cue) {
    current.entered = true;
    subtitle.textContent = current.line;
    subtitle.hidden = false;
    say(current);
  }
  if (clip.ended) finishIfReady(current);
}

function animate() {
  tick();
  if (run && !clip.ended) nextFrame = requestAnimationFrame(animate);
}

controls.addEventListener("submit", event => {
  event.preventDefault();
  if (!line.value.trim()) return;
  resetPlayback();
  const current = {
    line: line.value.trim(),
    cue: 2.05 + drafts[take].delay,
    mode: voice.checked ? deliveryMode() : "captions",
    voice: localVoice(),
    entered: false,
    speaking: false,
    fallback: false
  };
  run = current;
  state.textContent = current.mode === "captions" ? "播放中 · 字幕模式" : "播放中";
  stop.disabled = false;
  play.textContent = "↻ 重放这一版";
  // Activate the same audio element during this click on mobile browsers.
  // The actual line starts later, against the video's time.
  if (current.mode === "recorded" || current.mode === "imported") {
    if (current.mode === "imported") current.objectUrl = URL.createObjectURL(drafts[take].wav);
    audition.src = current.objectUrl || takes[take].audio;
    audition.muted = true;
    audition.play().catch(() => {});
    audition.pause();
    audition.muted = false;
  }
  clip.play().then(() => {
    if (run === current) animate();
  }).catch(() => {
    if (run !== current) return;
    resetPlayback();
    state.textContent = "片段未能播放，请检查本地素材后重试";
  });
});

controls.addEventListener("change", event => {
  if (event.target.name === "take") {
    resetPlayback();
    take = event.target.value;
    const selected = takes[take];
    const draft = drafts[take];
    clip.poster = selected.poster;
    clip.setAttribute("aria-label", "先看" + selected.shot + "，再看弱音推眼镜");
    clip.src = "media/take-" + take + ".mp4";
    audition.src = selected.audio;
    const slate = document.querySelector("#slate");
    slate.textContent = selected.label;
    slate.dataset.take = take;
    line.value = draft.line;
    controls.elements.delay.value = String(draft.delay);
    updateForm();
  } else if (event.target.name === "delay") {
    drafts[take].delay = Number(event.target.value);
    if (run) state.textContent = "时间已调整，下次播放生效";
  } else if (event.target === voice) {
    wantsVoice = voice.checked;
    updateVoiceControl();
    if (run) state.textContent = "声音设置将在下次播放生效";
  }
});

line.addEventListener("input", () => {
  if (drafts[take].line.trim() !== line.value.trim()) drafts[take].wav = null;
  drafts[take].line = line.value;
  updateForm();
  if (run) state.textContent = "台词已更新，下次播放生效";
});
wave.addEventListener("change", () => {
  const file = wave.files[0];
  wave.value = "";
  if (!file) return;
  if (!/\.wav$/i.test(file.name) || file.size === 0) {
    waveNote.textContent = "请选择有效的 WAV 音频文件。";
    return;
  }
  drafts[take].wav = file;
  updateForm();
  if (run) state.textContent = "配音已更新，下次播放生效";
});
stop.addEventListener("click", resetPlayback);
clip.addEventListener("timeupdate", tick);
clip.addEventListener("ended", tick);
clip.addEventListener("error", () => {
  if (run) resetPlayback();
  state.textContent = "片段未能载入，请检查本地素材";
});
window.addEventListener("pagehide", resetPlayback);
window.speechSynthesis?.addEventListener("voiceschanged", updateVoiceControl);
updateForm();
