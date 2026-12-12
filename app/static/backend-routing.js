/* Split website routing.
 * On the hosted website (window.IALP_SPLIT), AI requests go straight to the
 * owner's PC through its tunnel; everything else stays on the website origin
 * (Vercel light API + Supabase). The desktop app keeps one origin.
 * Keep AI_ROUTES in sync with app/deployment_role.py.
 */
const AI_ROUTES = [
  ["*", /^\/api\/web\/tasks(\/.*)?$/],
  ["POST", /^\/api\/assistant\/messages(-with-attachments)?$/],
  ["POST", /^\/api\/tools\/[^/]+\/run(-with-attachments)?$/],
  ["*", /^\/api\/llm(\/.*)?$/],
  ["*", /^\/api\/knowledge(\/.*)?$/],
  ["POST", /^\/api\/courses\/\d+\/materials$/],
  ["POST", /^\/api\/advisors\/students\/\d+\/risk-assessments$/],
  ["GET", /^\/api\/startup$/],
];
const AI_OFFLINE_MESSAGE = "The AI PC is offline right now. Courses, deadlines and files still work; AI tools return when the PC backend is started.";
const aiBackend = {
  split: Boolean(window.IALP_SPLIT), url: "", online: !window.IALP_SPLIT,
  ready: !window.IALP_SPLIT, stage: "", checkedAt: 0,
};

function isAiPath(path, method = "GET") {
  const bare = String(path).split("?")[0];
  const wanted = String(method || "GET").toUpperCase();
  return AI_ROUTES.some(([routeMethod, pattern]) => (routeMethod === "*" || routeMethod === wanted) && pattern.test(bare));
}

async function refreshAiBackend(force = false) {
  if (!aiBackend.split) return aiBackend;
  if (!force && Date.now() - aiBackend.checkedAt < 15000) return aiBackend;
  try {
    const response = await fetch("/api/ai-backend", {cache: "no-store"});
    const data = response.ok ? await response.json() : {};
    const url = /^https:\/\/[a-z0-9.-]+(:\d+)?$/i.test(data.url || "") ? data.url : "";
    Object.assign(aiBackend, {url, online: Boolean(data.online && url), ready: Boolean(data.ready && url), stage: data.stage || ""});
  } catch {
    Object.assign(aiBackend, {url: "", online: false, ready: false, stage: ""});
  }
  aiBackend.checkedAt = Date.now();
  document.dispatchEvent(new CustomEvent("ialp:ai-backend", {detail: {...aiBackend}}));
  return aiBackend;
}

function forgetAiBackend() { aiBackend.checkedAt = 0; }

/* Absolute URL for a request; throws a friendly error when the AI PC is offline. */
async function apiUrl(path, method = "GET") {
  if (!aiBackend.split || !isAiPath(path, method)) return path;
  await refreshAiBackend();
  if (!aiBackend.online) throw new Error(aiBackend.stage && !/offline/i.test(aiBackend.stage) ? `${AI_OFFLINE_MESSAGE} (${aiBackend.stage})` : AI_OFFLINE_MESSAGE);
  return aiBackend.url + path;
}
