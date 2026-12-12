export function setupVoice({ el, request, post, notifyError, addTurn, getReview }) {
  const status = el("voiceStatus"), draft = el("transcript"), player = el("player");
  const hold = el("holdVoice"), meter = el("micLevel");
  let current, audioUrl, recordingUrl;
  function clearRecording() {
    const clip = el("recordedClip");
    clip.pause();
    clip.removeAttribute("src");
    clip.load();
    if (recordingUrl) URL.revokeObjectURL(recordingUrl);
    recordingUrl = null;
    el("recordingPreview").hidden = true;
  }
  const active = turn => current === turn;
  function release(turn) {
    clearTimeout(turn.timer);
    cancelAnimationFrame(turn.frame);
    turn.stream?.getTracks().forEach(track => track.stop());
    turn.context?.close();
    turn.context = null;
    meter.hidden = true;
    hold.classList.remove("recording");
  }
  function controls() {
    hold.disabled = !!current && current.mode !== "hold";
    el("testAudio").disabled = el("voice").disabled = !!current;
    el("sendTranscript").disabled = !!current || !draft.value.trim() || !getReview();
  }
  function clearPlayer() {
    player.pause();
    player.removeAttribute("src");
    player.load();
    player.hidden = true;
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = null;
  }
  function reset() {
    const turn = current;
    current = null;
    if (turn) {
      turn.controller.abort();
      if (turn.recorder?.state === "recording") turn.recorder.stop();
      release(turn);
    }
    clearPlayer();
    clearRecording();
    draft.value = "";
    el("draftVoice").hidden = true;
    status.textContent = "Hold to record, then release to transcribe.";
    controls();
  }
  function start(mode) {
    if (current) return;
    clearPlayer();
    current = { mode, controller: new AbortController() };
    controls();
    return current;
  }
  function finish(turn, error) {
    if (!active(turn)) return;
    release(turn);
    current = null;
    if (error) {
      status.textContent = error.message;
      notifyError(error);
    }
    controls();
  }
  async function play(turn, text) {
    const response = await request("/voice/speech", { ...post({text: text.slice(0,4000)}), signal: turn.controller.signal });
    const audio = await response.blob();
    if (active(turn)) {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
      audioUrl = URL.createObjectURL(audio);
      player.src = audioUrl;
      player.hidden = false;
      await player.play();
    }
  }
  async function transcribe(turn, file) {
    status.textContent = "Transcribing…";
    const body = new FormData();
    body.append("file", file, file.name || ("recording." + (file.type.includes("mp4") ? "mp4" : file.type.includes("ogg") ? "ogg" : "webm")));
    let transcript, transcriptionError;
    try {
      const response = await request("/voice/transcriptions", {method:"POST", body, signal:turn.controller.signal});
      ({ transcript } = await response.json());
      if (!transcript.trim()) throw Error("No speech detected. Try again.");
    } catch (error) {
      if (turn.mode !== "test") throw error;
      transcriptionError = error;
    }
    if (!active(turn)) return;
    if (turn.mode === "test") {
      const recording = transcriptionError ? "Transcription: " + transcriptionError.message : 'Heard “' + transcript + '”.';
      const result = "Microphone recorded. " + recording;
      status.textContent = result + " Testing playback…";
      try {
        await play(turn, "Your CodeSense audio test is complete.");
      } catch (error) {
        throw Error(result + " Playback: " + error.message);
      }
      if (active(turn)) status.textContent = result + " Sample playback started.";
    } else {
      el("draftVoice").hidden = false;
      draft.value = transcript;
      status.textContent = "Edit the transcript, then send your question.";
      draft.focus();
    }
  }
  async function record(mode) {
    const turn = start(mode);
    if (!turn) return;
    try {
      status.textContent = "Waiting for microphone…";
      const stream = await navigator.mediaDevices.getUserMedia({audio:true});
      if (!active(turn) || turn.released) {
        stream.getTracks().forEach(track => track.stop());
        if (active(turn)) { status.textContent = "Hold again to record."; finish(turn); }
        return;
      }
      turn.stream = stream;
      turn.context = new AudioContext();
      const analyser = turn.context.createAnalyser();
      turn.context.createMediaStreamSource(stream).connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      meter.hidden = false;
      hold.classList.add("recording");
      function level() {
        analyser.getByteTimeDomainData(samples);
        meter.value = samples.reduce((max,x) => Math.max(max, Math.abs(x-128)/128),0);
        hold.style.setProperty("--amplitude", String(0.5 + meter.value * 2));
        turn.frame = requestAnimationFrame(level);
      }
      level();
      const recorder = turn.recorder = new MediaRecorder(stream);
      const chunks = [];
      recorder.ondataavailable = event => chunks.push(event.data);
      recorder.onerror = event => finish(turn, event.error || Error("Microphone recording failed."));
      recorder.onstop = async () => {
        if (!active(turn)) return;
        release(turn);
        try {
          const clip = new Blob(chunks, {type: recorder.mimeType});
          if (!clip.size || (mode === "hold" && performance.now() - turn.started < 350)) {
            throw Error("Recording too short. Hold the button until you finish speaking.");
          }
          clearRecording();
          recordingUrl = URL.createObjectURL(clip);
          el("recordedClip").src = recordingUrl;
          el("recordingPreview").hidden = false;
          const wav = await microphoneWav(clip);
          if (active(turn)) await transcribe(turn, wav);
          finish(turn);
        }
        catch (error) { finish(turn,error); }
      };
      recorder.start();
      turn.started = performance.now();
      status.textContent = mode === "test" ? "Say “Test my microphone” within four seconds." : "Recording… release to transcribe.";
      turn.timer = setTimeout(() => recorder.stop(), mode === "test" ? 4000 : 60000);
    } catch (error) { finish(turn,error); }
  }
  function stop() {
    if (current?.mode !== "hold") return;
    current.released = true;
    if (current.recorder?.state === "recording") current.recorder.stop();
  }
  hold.onpointerdown = event => {
    if (event.button !== 0) return;
    hold.setPointerCapture(event.pointerId);
    record("hold");
  };
  hold.onpointerup = hold.onlostpointercapture = stop;
  hold.onkeydown = event => {
    if ([" ", "Enter"].includes(event.key)) {
      event.preventDefault();
      if (!event.repeat) record("hold");
    }
  };
  hold.onkeyup = event => { if ([" ", "Enter"].includes(event.key)) stop(); };
  window.addEventListener("blur", stop);
  el("testAudio").onclick = () => record("test");
  draft.oninput = controls;
  el("voice").onclick = async () => {
    const file = el("audio").files[0];
    if (!file) return notifyError(Error("Choose an audio file first."));
    const turn = start("file");
    if (!turn) return;
    try { await transcribe(turn,file); finish(turn); } catch (error) { finish(turn,error); }
  };
  el("sendTranscript").onclick = async () => {
    const turn = start("send");
    if (!turn) return;
    try {
      status.textContent = "Asking about this review…";
      const question = draft.value.trim();
      const response = await request("/voice/reviews/"+getReview()+"/discussion", {
        ...post({text:question}), signal:turn.controller.signal,
      });
      const {answer} = await response.json();
      if (!active(turn)) return;
      const spoken = addTurn(question, answer);
      draft.value = "";
      el("draftVoice").hidden = true;
      status.textContent = "Preparing spoken answer…";
      let remaining = spoken.trim();
      while (remaining && active(turn)) {
        let end = Math.min(remaining.length, 4000);
        if (end < remaining.length) {
          const space = remaining.lastIndexOf(" ", end);
          if (space > 0) end = space;
        }
        await play(turn, remaining.slice(0, end));
        remaining = remaining.slice(end).trimStart();
        if (remaining && active(turn) && !player.ended) {
          await new Promise((resolve, reject) => {
            const cleanup = () => {
              player.removeEventListener("ended", done);
              player.removeEventListener("error", failed);
              turn.controller.signal.removeEventListener("abort", done);
            };
            const done = () => { cleanup(); resolve(); };
            const failed = () => { cleanup(); reject(Error("Audio playback failed.")); };
            player.addEventListener("ended", done);
            player.addEventListener("error", failed);
            turn.controller.signal.addEventListener("abort", done);
          });
        }
      }
      if (active(turn)) status.textContent = "Answer ready.";
      finish(turn);
    } catch (error) { finish(turn,error); }
  };
  controls();
  return reset;
}

// Normalize browser-specific MediaRecorder containers to mono 16 kHz PCM for STT.
async function microphoneWav(clip) {
  const decoder = new OfflineAudioContext(1, 1, 16000);
  const decoded = await decoder.decodeAudioData(await clip.arrayBuffer());
  const renderer = new OfflineAudioContext(1, decoded.length, decoded.sampleRate);
  const source = renderer.createBufferSource();
  source.buffer = decoded;
  source.connect(renderer.destination);
  source.start();
  const pcm = (await renderer.startRendering()).getChannelData(0);
  const bytes = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(bytes);
  function tag(offset, text) {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  }
  tag(0, "RIFF");
  view.setUint32(4, bytes.byteLength - 8, true);
  tag(8, "WAVE");
  tag(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, decoded.sampleRate, true);
  view.setUint32(28, decoded.sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  tag(36, "data");
  view.setUint32(40, pcm.length * 2, true);
  let peak = 0;
  for (const sample of pcm) peak = Math.max(peak, Math.abs(sample));
  if (peak < 0.0001) throw Error("The recording is silent. Select the correct microphone in your browser and try again.");
  const gain = Math.min(8, 0.95 / peak);
  for (let i = 0; i < pcm.length; i++) view.setInt16(44 + i * 2, pcm[i] * gain * 32767, true);
  return new File([bytes], "recording.wav", {type: "audio/wav"});
}
