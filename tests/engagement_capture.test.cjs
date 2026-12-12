const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { FRAME_COUNT, WINDOW_MS, sampleFrames, capture } = require('../app/static/engagement-capture.js');

test('eight distinct captures span the complete training window', async () => {
  let clock = 0, number = 0;
  const progress = [];
  const result = await sampleFrames({ now: () => clock, wait: async ms => { clock += ms; },
    readFrame: () => `frame-${number++}`, onProgress: value => progress.push(value) });
  assert.equal(FRAME_COUNT, 8);
  assert.equal(WINDOW_MS, 8800);
  assert.equal(new Set(result.frames).size, 8);
  assert.equal(result.timestampsMs[7] - result.timestampsMs[0], 8800);
  assert.equal(progress.at(-1).remainingSeconds, 0);
});

test('cancellation prevents subsequent frames', async () => {
  const controller = new AbortController();
  let count = 0, clock = 0;
  await assert.rejects(sampleFrames({ signal: controller.signal, now: () => clock,
    wait: async ms => { clock += ms; }, readFrame: () => { count++; controller.abort(); return 'frame'; } }),
    { name: 'AbortError' });
  assert.equal(count, 1);
});

test('delayed background scheduling fails instead of collecting a burst', async () => {
  let clock = 0;
  await assert.rejects(sampleFrames({ now: () => clock, wait: async ms => { clock += ms + 600; },
    readFrame: () => 'frame' }), /timing was interrupted/);
});

function fixture() {
  let stops = 0, clears = 0, pauses = 0;
  const track = { readyState: 'live', stop: () => { stops++; track.readyState = 'ended'; } };
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] };
  const video = { srcObject: null, readyState: 2, videoWidth: 640, videoHeight: 480, currentTime: 0,
    play: async () => {}, pause: () => { pauses++; } };
  const canvas = { width: 320, height: 240, getContext: () => ({ drawImage: () => {}, clearRect: () => { clears++; } }),
    toDataURL: () => 'data:image/jpeg;base64,test' };
  return { stream, video, canvas, state: () => ({ stops, clears, pauses }) };
}

test('camera tracks and image buffers are released on successful capture', async () => {
  const f = fixture();
  const result = await capture({ ...f, getUserMedia: async () => f.stream,
    sample: async ({ readFrame }) => ({ frames: [readFrame()], timestampsMs: [0] }) });
  assert.equal(result.frames.length, 1);
  assert.deepEqual(f.state(), { stops: 1, clears: 1, pauses: 1 });
  assert.equal(f.video.srcObject, null);
  assert.equal(f.canvas.width, 640);
});

test('capture error releases the camera without behavioral auto-submission', async () => {
  const f = fixture();
  await assert.rejects(capture({ ...f, getUserMedia: async () => f.stream,
    sample: async () => { throw new Error('disconnected'); } }), /disconnected/);
  assert.equal(f.state().stops, 1);
  const source = fs.readFileSync('app/static/tool-actions.js', 'utf8');
  assert.ok(!source.includes('Camera unavailable; using consented behavioral signals only'));
  assert.match(source, /payload\.image_frame_timestamps_ms = captured\.timestampsMs/);
});

test('a frozen video is rejected instead of duplicating the same camera frame', async () => {
  const f = fixture();
  await assert.rejects(capture({ ...f, getUserMedia: async () => f.stream,
    sample: async ({ readFrame }) => { readFrame(); readFrame(); } }), /stopped updating/);
  assert.equal(f.state().stops, 1);
});

test('permission granted after cancellation immediately releases the late stream', async () => {
  const f = fixture(), controller = new AbortController();
  let grant;
  const promise = capture({ ...f, signal: controller.signal,
    getUserMedia: () => new Promise(resolve => { grant = resolve; }) });
  controller.abort();
  await assert.rejects(promise, { name: 'AbortError' });
  grant(f.stream);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(f.state().stops, 1);
  assert.equal(f.video.srcObject, null);
});

test('local page loads capture helper before main app', () => {
  const source = fs.readFileSync('app/static/index.html', 'utf8');
  assert.ok(source.indexOf('/static/engagement-capture.js') < source.indexOf('/static/app.js'));
  assert.ok(!source.includes('one-frame camera'));
});
