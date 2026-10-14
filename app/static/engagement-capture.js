/* Eight consented samples across the training-time temporal window. */
(function (root) {
  "use strict";
  const FRAME_COUNT = 8;
  const WINDOW_MS = 8800;
  const abortError = () => new DOMException("Camera capture cancelled", "AbortError");
  const check = (signal) => { if (signal?.aborted) throw abortError(); };

  function sleep(ms, signal) {
    check(signal);
    return new Promise((resolve, reject) => {
      const done = () => { signal?.removeEventListener("abort", cancel); resolve(); };
      const timer = setTimeout(done, Math.max(0, ms));
      const cancel = () => { clearTimeout(timer); signal?.removeEventListener("abort", cancel); reject(abortError()); };
      signal?.addEventListener("abort", cancel, { once: true });
    });
  }

  function abortable(promise, signal, timeoutMs) {
    check(signal);
    return new Promise((resolve, reject) => {
      const finish = (callback, value) => {
        clearTimeout(timer);
        signal?.removeEventListener("abort", cancel);
        callback(value);
      };
      const cancel = () => finish(reject, abortError());
      const timer = setTimeout(() => finish(reject, new Error("Camera did not become ready in time")), timeoutMs);
      signal?.addEventListener("abort", cancel, { once: true });
      Promise.resolve(promise).then(value => finish(resolve, value), error => finish(reject, error));
    });
  }

  async function sampleFrames({ readFrame, signal, onProgress = () => {}, now = () => performance.now(), wait = sleep }) {
    const frames = [], timestampsMs = [], started = now();
    const interval = WINDOW_MS / (FRAME_COUNT - 1);
    for (let index = 0; index < FRAME_COUNT; index += 1) {
      check(signal);
      await wait(Math.max(0, started + index * interval - now()), signal);
      check(signal);
      const elapsed = now() - started;
      // Background throttling must not collapse late frames into a burst.
      if (elapsed > index * interval + 500) throw new Error("Camera timing was interrupted; keep this window visible and retry");
      frames.push(await readFrame());
      timestampsMs.push(Math.round(elapsed));
      onProgress({ captured: index + 1, total: FRAME_COUNT, remainingSeconds: Math.ceil(Math.max(0, WINDOW_MS - elapsed) / 1000) });
    }
    return { frames, timestampsMs };
  }

  async function capture({ video, canvas, signal, onProgress, getUserMedia = options => navigator.mediaDevices.getUserMedia(options), sample = sampleFrames }) {
    let stream = null, finished = false;
    const release = () => { stream?.getTracks().forEach(track => track.stop()); };
    try {
      check(signal);
      const permission = getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
      // A browser permission prompt may resolve after cancellation/timeout.
      const granted = Promise.resolve(permission).then(value => {
        stream = value;
        if (finished || signal?.aborted) { release(); throw abortError(); }
        return value;
      });
      stream = await abortable(granted, signal, 20000);
      signal?.addEventListener("abort", release, { once: true });
      video.srcObject = stream;
      await abortable(video.play(), signal, 10000);
      const readyAt = performance.now();
      while (video.readyState < 2 || !video.videoWidth) {
        if (performance.now() - readyAt > 10000) throw new Error("Camera did not provide usable frames");
        await sleep(50, signal);
      }
      // Preserve the camera aspect ratio, bounded to 640 px on the long edge.
      const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Camera canvas unavailable");
      let lastVideoTime = -Infinity;
      return await sample({ signal, onProgress, readFrame: () => {
        if (stream.getVideoTracks().some(track => track.readyState === "ended")) throw new Error("Camera disconnected");
        if (!Number.isFinite(video.currentTime) || video.currentTime <= lastVideoTime) throw new Error("Camera stopped updating; retry the sample");
        lastVideoTime = video.currentTime;
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL("image/jpeg", .85);
      } });
    } finally {
      finished = true;
      signal?.removeEventListener("abort", release);
      release();
      video.pause();
      video.srcObject = null;
      // Do not leave the last camera image on a hidden canvas.
      canvas.getContext("2d")?.clearRect(0, 0, canvas.width, canvas.height);
    }
  }

  const api = { FRAME_COUNT, WINDOW_MS, sampleFrames, capture };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.IALPEngagementCapture = api;
})(typeof window === "undefined" ? globalThis : window);
