(() => {
  const button = document.querySelector('#meeting-mic');
  const note = document.querySelector('#mic-note');
  if (!button || !note) return;
  const seconds = 12;
  let stopRecording;
  let generation = 0;
  let abortUpload;
  const reset = () => {
    generation++;
    abortUpload?.abort();
    stopRecording?.();
    note.textContent = '';
  };
  for (const id of ['new-project', 'next-meeting']) {
    document.getElementById(id)?.addEventListener('click', reset, {capture:true});
  }

  function wav(samples, sampleRate) {
    const rate = 16000;
    const length = Math.floor(samples.length * rate / sampleRate);
    const data = new ArrayBuffer(44 + length * 2);
    const view = new DataView(data);
    const text = (offset, str) => Array.from(str).forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
    text(0, 'RIFF'); view.setUint32(4, data.byteLength - 8, true); text(8, 'WAVE');
    text(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
    view.setUint16(22, 1, true); view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, 'data');
    view.setUint32(40, length * 2, true);
    for (let i = 0; i < length; i++) {
      const start = Math.floor(i * sampleRate / rate);
      const end = Math.max(start + 1, Math.floor((i + 1) * sampleRate / rate));
      let sum = 0;
      for (let j = start; j < end; j++) sum += samples[j];
      view.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, sum / (end - start))) * 32767), true);
    }
    return new Blob([data], {type:'audio/wav'});
  }

  button.addEventListener('click', async () => {
    if (stopRecording) { stopRecording(); return; }
    if (document.getElementById('analyze')?.disabled) return;
    const active = generation;
    button.disabled = true;
    let stream, ctx, timer;
    const release = async () => {
      clearTimeout(timer);
      stream?.getTracks().forEach(track => track.stop());
      if (ctx && ctx.state !== 'closed') await ctx.close();
    };
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true}});
      if (active !== generation) { await release(); button.disabled = false; return; }
      ctx = new AudioContext();
      await ctx.resume();
      if (active !== generation) { await release(); button.disabled = false; return; }
      const source = ctx.createMediaStreamSource(stream);
      const capture = ctx.createScriptProcessor(1024, 1, 1);
      const muted = ctx.createGain(); muted.gain.value = 0;
      const parts = [];
      let frames = 0;
      let lastSpeechFrame = 0;
      let voicedFrames = 0;
      const maxFrames = seconds * ctx.sampleRate;
      capture.onaudioprocess = e => {
        const part = e.inputBuffer.getChannelData(0).slice(0, Math.max(0, maxFrames - frames));
        if (!part.length) return;
        parts.push(part);
        frames += part.length;
        let energy = 0;
        for (const value of part) energy += value * value;
        if (energy / part.length > 0.000063) {
          lastSpeechFrame = frames;
          voicedFrames += part.length;
        }
        if (voicedFrames >= ctx.sampleRate * 0.10 && frames - lastSpeechFrame >= ctx.sampleRate * 0.52) {
          void stopRecording?.();
        }
      };
      source.connect(capture); capture.connect(muted); muted.connect(ctx.destination);
      note.textContent = '듣고 있습니다. 말이 끝나면 자동으로 분석합니다. 최대 12초입니다.';
      button.textContent = '녹음 종료 · 전사'; button.disabled = false;
      stopRecording = async () => {
        if (!stopRecording) return;
        stopRecording = null; button.disabled = true;
        capture.onaudioprocess = null;
        const rate = ctx.sampleRate; source.disconnect(); capture.disconnect();
        try {
          await release();
          if (active !== generation) return;
          if (!voicedFrames) throw Error('목소리가 들리지 않았습니다. 다시 말해 주세요.');
          if (frames < rate * 0.25) throw Error('발언이 너무 짧습니다. 다시 녹음해 주세요.');
          const audio = new Float32Array(frames);
          let offset = 0;
          for (const part of parts) { audio.set(part, offset); offset += part.length; }
          note.textContent = '한국어 발언을 받아쓰고 있습니다.';
          abortUpload = new AbortController();
          const response = await fetch('/meeting/api/transcribe', {method:'POST',signal:abortUpload.signal,headers:{'Content-Type':'audio/wav'},body:wav(audio,rate)});
          const result = await response.json();
          if (active !== generation) return;
          if (!response.ok || !result.text) throw Error(typeof result.detail === 'string' ? result.detail : '전사할 수 없습니다. 직접 입력해 주세요.');
          const target = document.getElementById(button.dataset.input);
          if (!target) throw Error('입력란을 찾을 수 없습니다.');
          target.value = result.text; target.dispatchEvent(new Event('input',{bubbles:true}));
          if (document.getElementById('analyze').disabled) {
            note.textContent = '받아쓴 발언을 확인하고 분석 버튼을 눌러 주세요.';
          } else {
            note.textContent = '받아쓴 발언을 현행 합의와 대조합니다.';
            target.form.requestSubmit();
          }
        } catch (e) { if (active === generation) note.textContent = e.message || '전사에 실패했습니다. 직접 입력해 주세요.'; }
        finally { abortUpload = null; button.textContent = '마이크로 입력'; button.disabled = false; }
      };
      timer = setTimeout(() => stopRecording?.(), seconds * 1000);
    } catch { await release(); button.disabled = false; button.textContent = '마이크로 입력'; if (active === generation) note.textContent = '마이크를 열 수 없습니다. 권한을 확인하거나 직접 입력해 주세요.'; }
  });
})();
