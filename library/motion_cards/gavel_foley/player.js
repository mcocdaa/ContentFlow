(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const tracks = ['a', 'b'];
  const heard = new Set();
  const clip = get('clip');
  const audio = get('sound');
  const status = get('status');
  let controller = null;
  let guessed = false;

  function stop() {
    controller?.abort();
    clip.pause();
    audio.pause();
    for (const id of tracks) get('listen-' + id).classList.remove('playing');
    get('compare').classList.remove('playing');
  }

  function updateControls() {
    for (const id of tracks) {
      get('listen-' + id).textContent = (heard.has(id) ? '↻ 再听 ' : '▶ 听 ') + id.toUpperCase();
      get('guess-' + id).disabled = guessed || heard.size < tracks.length;
    }
  }

  function playback(element, source, signal, startAt = 0) {
    return new Promise((resolve, reject) => {
      if (signal.aborted) { resolve(false); return; }
      let previousTime = -1;
      // Some browsers load local MP4 metadata but never start the decoder or emit an error.
      const progressCheck = setInterval(() => {
        if (element.currentTime === previousTime) fail();
        previousTime = element.currentTime;
      }, 2500);
      function seek() {
        if (startAt > 0) element.currentTime = Math.min(startAt, element.duration);
      }
      function cleanup() {
        clearInterval(progressCheck);
        element.removeEventListener('loadedmetadata', seek);
        element.removeEventListener('ended', ended);
        element.removeEventListener('error', fail);
        signal.removeEventListener('abort', abort);
      }
      function ended() { cleanup(); resolve(true); }
      function abort() { cleanup(); resolve(false); }
      function fail() { cleanup(); reject(new Error('媒体播放失败')); }
      element.addEventListener('loadedmetadata', seek, {once: true});
      element.addEventListener('ended', ended);
      element.addEventListener('error', fail);
      signal.addEventListener('abort', abort, {once: true});
      element.src = source;
      element.play().catch(fail);
    });
  }

  async function listen(id) {
    stop();
    controller = new AbortController();
    const {signal} = controller;
    let usedAudio = false;
    const isComparison = id === 'blind-ab';
    const label = isComparison ? 'A → B' : id.toUpperCase();
    const button = isComparison ? get('compare') : get('listen-' + id);
    button.classList.add('playing');
    status.textContent = '正在放映 ' + label + '…';
    clip.hidden = false;
    try {
      if (!await playback(clip, 'media/' + id + '.mp4', signal)) return;
    } catch {
      if (signal.aborted) return;
      const elapsed = clip.currentTime;
      clip.pause();
      clip.removeAttribute('src');
      clip.load();
      clip.hidden = true;
      usedAudio = true;
      status.textContent = '正在播放 ' + label + ' 的纯音频…';
      try {
        if (!await playback(audio, 'media/' + id + '.wav', signal, elapsed)) return;
      } catch {
        if (signal.aborted) return;
        audio.pause();
        button.classList.remove('playing');
        status.textContent = '当前设备未能播放。请检查声音输出，或';
        const link = document.createElement('a');
        link.href = 'media/' + id + '.wav';
        link.textContent = '单独打开这段录音';
        status.append(link, '。');
        return;
      }
    }
    if (signal.aborted) return;
    button.classList.remove('playing');
    if (!isComparison) heard.add(id);
    updateControls();
    const note = usedAudio ? '本次用纯音频播放。' : '';
    if (heard.size < tracks.length) {
      status.textContent = note + '还可以听另一个版本。';
    } else {
      status.textContent = note + (guessed ? '回放结束。' : '两个版本听完了，现在可以猜了。');
    }
  }

  for (const id of tracks) {
    get('listen-' + id).addEventListener('click', () => listen(id));
    get('guess-' + id).addEventListener('click', () => {
      if (heard.size < tracks.length || guessed) return;
      stop();
      guessed = true;
      updateControls();
      get('verdict').textContent = id === 'a' ? '猜对了，钥匙在 A。' : '这次是 A。你听到的 B 是木勺。';
      get('answer').hidden = false;
      status.textContent = '已揭晓，可以连续对比两版。';
    });
  }
  get('compare').addEventListener('click', () => listen('blind-ab'));
  get('reset').addEventListener('click', () => {
    stop();
    heard.clear();
    guessed = false;
    clip.hidden = true;
    get('answer').hidden = true;
    get('answer').querySelector('details').open = false;
    status.textContent = 'A 和 B 都可以反复听。';
    updateControls();
    get('listen-a').focus();
  });
})();
