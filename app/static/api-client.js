/* Authenticated API requests and queued AI-job polling.
 * Uses state and connection handlers supplied by app.js when called.
 */
async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = state.token;
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await aiFetch(path, { ...options, headers });
  if (response.status === 401 && path !== "/api/auth/login" && !path.startsWith("/api/campus")) {
    if (state.token === token) logout();
    throw new Error("Your session expired");
  }
  if (!response.ok) {
    let body = {};
    try { body = await response.json(); } catch {}
    throw new Error(body.detail || "Request failed");
  }
  return response.status === 204 ? null : response.json();
}

function authHeaders() {
  return state.token ? { Authorization: `Bearer ${state.token}` } : {};
}

/* backend-routing.js is optional (unit tests and older builds load this file alone). */
function routesToPc(path, method) {
  return typeof aiBackend !== "undefined" && aiBackend.split && isAiPath(path, method);
}
async function resolveApiUrl(path, method) {
  return typeof apiUrl === "function" ? apiUrl(path, method) : path;
}
function retryPcLookup() {
  if (typeof forgetAiBackend === "function") { forgetAiBackend(); refreshAiBackend(true); }
}

async function aiFetch(path, options = {}) {
  const { onProgress, onTask, ...requestOptions } = options;
  let queuedPath;
  if (options.method === "POST") {
    if (path === "/api/assistant/messages") queuedPath = "/api/web/tasks/assistant";
    if (path === "/api/assistant/messages-with-attachments") queuedPath = "/api/web/tasks/assistant-with-attachments";
    const tool = path.match(/^\/api\/tools\/([^/]+)\/(run|run-with-attachments)$/);
    if (tool && window.IALP_WEB_QUEUE) queuedPath = `/api/web/tasks/tools/${tool[1]}${tool[2] === "run" ? "" : "/attachments"}`;
  }
  const target = queuedPath || path;
  const method = requestOptions.method || "GET";
  const toPc = routesToPc(target, method);
  const url = await resolveApiUrl(target, method);
  let response;
  try { response = await fetch(url, requestOptions); }
  catch {
    if (toPc) { retryPcLookup(); throw new Error("The AI PC could not be reached. It may have just gone offline or restarted; wait a moment and retry. Your saved chats have not been deleted."); }
    markBackendOffline(); throw new Error("The website backend is unreachable. Check your internet connection, then retry. Your saved chats have not been deleted.");
  }
  if ([502, 503, 504, 530].includes(response.status)) {
    if (toPc) retryPcLookup(); else checkBackendAvailability();
  }
  if (!queuedPath || response.status !== 202) return response;
  const { task_id } = await response.json();
  onTask?.(task_id);
  const token = state.token;
  onProgress?.({stage: "queued", detail: "Waiting for the PC", tools: {}, outputs: []});
  const deadline = Date.now() + 30 * 60 * 1000;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    if (state.token !== token) throw new Error("Your account changed while this request was running.");
    let status;
    try { status = await fetch(await resolveApiUrl(`/api/web/tasks/${task_id}`, "GET"), { headers: authHeaders(), cache: "no-store" }); }
    catch (error) { if (!toPc) markBackendOffline(); else if (!aiBackend.online) throw error; else retryPcLookup(); throw new Error("Connection lost while processing. The PC may still be working. Reconnect and check this chat's history before submitting again."); }
    if (!status.ok) return status;
    const result = await status.json();
    if (result.progress) onProgress?.(result.progress);
    if (result.status === "cancelling") onProgress?.({stage: "cancelling", detail: "Cancellation requested. Waiting for the active GPU call to finish safely; no new reply will be saved.", tools: {}, outputs: []});
    if (result.status === "cancelled") return new Response(JSON.stringify({detail: result.error || "Cancelled by you."}), {status: 409, headers: {"Content-Type": "application/json"}});
    if (result.status === "completed") return new Response(JSON.stringify(result.result), { status: 200, headers: { "Content-Type": "application/json" } });
    if (result.status === "failed") return new Response(JSON.stringify({ detail: result.error || "The AI request failed" }), { status: 422, headers: { "Content-Type": "application/json" } });
  }
  throw new Error("This request is taking unusually long. Check the PC backend; completed chat replies remain in your history.");
}
