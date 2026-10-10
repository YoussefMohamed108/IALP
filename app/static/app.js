const state = {
  token: localStorage.getItem("ialp_token"),
  user: null,
  assistantConversationId: null,
  assistantConversations: [],
  assistantMessages: [],
  assistantBusy: false,
  assistantTaskId: null,
  assistantRetryMessageId: null,
  backendAvailable: null,
  tools: [],
  courses: [],
  activities: [],
  calendarActivities: [],
  calendarMonth: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
  people: [],
  selectedCourseId: null,
  activeTool: null,
  activeRiskStudent: null,
  engagementOpenedAt: null,
  engagementFocusChanges: 0,
  engagementStream: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const demo = {
  admin: ["admin@ialp.local", "Admin123!"],
  teacher: ["teacher@ialp.local", "Teacher123!"],
  student: ["student@ialp.local", "Student123!"],
  advisor: ["advisor@ialp.local", "Advisor123!"],
};
const chatCommands = [
  { command: "/quiz", name: "Quiz generator", description: "Create practice questions from lecture material", icon: "QZ" },
  { command: "/summary", name: "Slide summarizer", description: "Summarize a lecture and its key points", icon: "SS" },
  { command: "/tutor", name: "Socratic tutor", description: "Ask for an explanation or guided hints", icon: "ST" },
];
let activeChatCommand = 0;
let llmSettingsLocked = false;
let geminiCanManage = false;
let geminiEnabled = false;

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = state.token;
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await aiFetch(path, { ...options, headers });
  if (response.status === 401 && path !== "/api/auth/login") {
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

async function aiFetch(path, options = {}) {
  const { onProgress, onTask, ...requestOptions } = options;
  let queuedPath;
  if (options.method === "POST") {
    if (path === "/api/assistant/messages") queuedPath = "/api/web/tasks/assistant";
    if (path === "/api/assistant/messages-with-attachments") queuedPath = "/api/web/tasks/assistant-with-attachments";
    const tool = path.match(/^\/api\/tools\/([^/]+)\/(run|run-with-attachments)$/);
    if (tool && window.IALP_WEB_QUEUE) queuedPath = `/api/web/tasks/tools/${tool[1]}${tool[2] === "run" ? "" : "/attachments"}`;
  }
  let response;
  try { response = await fetch(queuedPath || path, requestOptions); }
  catch { markBackendOffline(); throw new Error("The PC backend is unreachable. Check the launcher and internet connection, then retry. Your saved chats have not been deleted."); }
  if ([502, 503, 504, 530].includes(response.status)) {
    checkBackendAvailability();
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
    try { status = await fetch(`/api/web/tasks/${task_id}`, { headers: authHeaders(), cache: "no-store" }); }
    catch { markBackendOffline(); throw new Error("Connection lost while processing. The PC may still be working. Reconnect and check this chat's history before submitting again."); }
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

function toast(message, error = false) {
  const element = $("#toast");
  element.textContent = message;
  element.className = `toast show${error ? " error" : ""}`;
  clearTimeout(element.timer);
  element.timer = setTimeout(() => { element.className = "toast"; }, 2800);
}

function initials(name) {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}

function label(slug) {
  return slug.split("-").map((part) => part[0].toUpperCase() + part.slice(1)).join(" ");
}

function quizOptionsFromInput(input) {
  const options = {};
  const count = input.match(/\b([1-9]|[12]\d|30)\b/);
  if (count) options.question_count = Number(count[1]);
  const types = [];
  if (/\b(mcq|multiple[ -]choice)\b/i.test(input)) types.push("mcq");
  if (/\bshort[ -]answer\b/i.test(input)) types.push("short_answer");
  if (/\bessay\b/i.test(input)) types.push("essay");
  if (types.length) options.question_types = types;
  return options;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[character]);
}

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / (1024 ** index)).toFixed(index ? 1 : 0)} ${units[index]}`;
}

async function login(email, password) {
  const result = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
  state.token = result.token;
  state.user = result.user;
  localStorage.setItem("ialp_token", state.token);
  await enterApp();
}

function logout() {
  localStorage.removeItem("ialp_token");
  state.token = null;
  state.user = null;
  state.courses = [];
  state.activities = [];
  state.calendarActivities = [];
  state.people = [];
  state.selectedCourseId = null;
  state.assistantDocuments = [];
  state.assistantSelectedDocumentIds = null;
  state.assistantAttachmentLimits = null;
  state.assistantConversationDocuments = [];
  state.assistantConversationId = null;
  state.assistantConversations = [];
  state.assistantMessages = [];
  state.assistantBusy = false;
  state.assistantTaskId = null;
  state.assistantRetryMessageId = null;
  $("#assistantCancel").classList.add("hidden");
  $("#assistantLanguage").value = "English";
  $("#assistantLevel").value = "intermediate";
  $("#assistantHistory").innerHTML = "";
  $("#assistantHistorySearch").value = "";
  $("#assistantChatTitle").textContent = "New chat";
  $("#assistantMemoryNotes").value = "";
  $("#assistantLearningPreference").value = "";
  $("#assistantMemoryEnabled").checked = true;
  $("#assistantOlderMessages").classList.add("hidden");
  $("#assistantRenameChat").disabled = true;
  $("#assistantNewChat").disabled = false;
  $("#assistantCourse").innerHTML = "";
  $("#assistantCourse").disabled = false;
  $("#assistantFiles").disabled = false;
  $("#assistantSend").innerHTML = 'Send <span>→</span>';
  $("#assistantSavedContext").innerHTML = "";
  $("#materialCourse").innerHTML = "";
  $("#enrollmentCourse").innerHTML = "";
  $("#courseworkCourse").innerHTML = '<option value="">All courses</option>';
  ["#metricGrid", "#recentJobs", "#upcomingActivities", "#recentCourseList", "#courseGrid", "#calendarGrid", "#courseDetailMaterials", "#courseDetailActivities", "#peopleTable", "#analyticsTable", "#analyticsSummary", "#institutionalAnalytics", "#materialList", "#courseworkList", "#auditTable"].forEach((selector) => { $(selector).innerHTML = ""; });
  $("#assistantMessages").innerHTML = "";
  $("#assistantPrompt").value = "";
  hideChatCommandMenu();
  $("#assistantFiles").value = "";
  const notification = $("#toast");
  clearTimeout(notification.timer);
  notification.className = "toast";
  notification.textContent = "";
  $("#appView").classList.add("hidden");
  $("#loginView").classList.remove("hidden");
}

async function enterApp() {
  if (!state.user) state.user = await api("/api/auth/me");
  $("#loginView").classList.add("hidden");
  $("#appView").classList.remove("hidden");
  $("#userName").textContent = state.user.full_name;
  $("#userRole").textContent = { admin: "Site administrator", teacher: "Lecturer", student: "Student", advisor: "Academic advisor" }[state.user.role] || state.user.role;
  $("#userInitials").textContent = initials(state.user.full_name);
  $("#metricGrid").innerHTML = '<div class="empty-state">Loading your dashboard…</div>';
  $("#peopleNavLabel").textContent = state.user.role === "admin" ? "Site users" : "Participants";
  $("#peopleHeading").textContent = state.user.role === "admin" ? "Site users" : "Participants";
  $("#peopleDescription").textContent = state.user.role === "admin" ? "Provision university accounts and assign academic roles. Lecturers enrol existing students into their units." : "Students enrolled in your assigned units appear here. Manage enrolments from My courses.";
  const isManager = ["admin", "teacher"].includes(state.user.role);
  $$(".manager-only").forEach((element) => element.classList.toggle("hidden", !isManager));
  $$(".analytics-only").forEach((element) => element.classList.toggle("hidden", !["admin", "teacher", "advisor"].includes(state.user.role)));
  $$(".admin-only").forEach((element) => element.classList.toggle("hidden", state.user.role !== "admin"));
  $$(".student-only").forEach((element) => element.classList.toggle("hidden", state.user.role !== "student"));
  $("#newRole").innerHTML = '<option value="student">Student</option><option value="teacher">Lecturer</option><option value="advisor">Academic advisor</option><option value="admin">Site administrator</option>';
  await navigate("overview");
  await Promise.all([
    loadOverview(),
    loadTools(),
    loadCourses(),
    loadActivities(),
    loadAssistantPreference(),
  ]);
}

async function loadOverview() {
  const token = state.token;
  const role = state.user.role;
  const [data, study] = await Promise.all([api("/api/dashboard"), api("/api/dashboard/study")]);
  if (state.token !== token) return;
  renderStudyHome(study);
  const copy = {
    admin: ["Site dashboard", "Manage accounts and units, then review the platform's health and academic activity."],
    teacher: ["Teaching dashboard", "Open your units to manage learning materials, activities and participants."],
    student: ["Your learning dashboard", "Open your enrolled units, review resources and keep track of deadlines."],
    advisor: ["Student support dashboard", "Review only the students assigned to you and coordinate supportive outreach."],
  }[role];
  $("#welcomeHeading").textContent = copy[0];
  $("#welcomeCopy").textContent = copy[1];
  const labels = {
    admin: { users: "Total users", teachers: "Teachers", students: "Students", courses: "Active courses" },
    teacher: { courses: "My courses", students: "My students", ai_jobs: "AI jobs", tools: "Module contracts" },
    student: { courses: "My courses", knowledge: "Knowledge score", engagement: "Engagement", tools: "Available tools" },
    advisor: { assigned_students: "Assigned students", tools: "Support tools" },
  }[role];
  $("#metricGrid").innerHTML = Object.entries(data.metrics).map(([key, value]) => `<article class="metric-card"><span><i></i>${labels[key] || key}</span><strong>${escapeHtml(value)}${["knowledge", "engagement"].includes(key) ? "%" : ""}</strong></article>`).join("");
  $("#recentJobs").innerHTML = data.recent_jobs.length
    ? data.recent_jobs.map((job) => `<div class="activity-item"><span class="activity-symbol">AI</span><div><strong>${escapeHtml(label(job.module))}</strong><small>${job.latency_ms} ms · ${escapeHtml(job.status)}</small></div><time>${new Date(job.created_at).toLocaleDateString()}</time></div>`).join("")
    : '<div class="empty-state">Module activity will appear here after integration tests.</div>';
}

async function loadTools() {
  const token = state.token;
  const tools = await api("/api/tools");
  if (state.token !== token) return;
  state.tools = tools;
  const dedicated = state.tools.filter((tool) => !["quiz-generator", "slide-summarizer", "tutoring-chatbot"].includes(tool.slug));
  $("#toolGrid").innerHTML = dedicated.length ? dedicated.map((tool) => `<article class="tool-card"><span class="tool-icon">${escapeHtml(tool.icon)}</span><h4>${escapeHtml(tool.name)}</h4><p>${escapeHtml(tool.description)}</p><button data-tool="${tool.slug}">Open tool →</button></article>`).join("") : '<p class="muted">No dedicated tools are available for this role.</p>';
  $$('[data-tool]').forEach((button) => { button.onclick = () => openTool(button.dataset.tool); });
}

function setSpecializedToolsExpanded(expanded) {
  $("#specializedToolsBody").hidden = !expanded;
  $("#specializedToolsToggle").setAttribute("aria-expanded", String(expanded));
  $("#specializedToolsToggle").textContent = expanded ? "Hide specialized tools" : "Show specialized tools";
}

function openTool(slug) {
  if (slug === "dropout-predictor") {
    navigate("analytics");
    toast("Choose an assigned student to calculate an explainable risk estimate");
    return;
  }
  state.activeTool = state.tools.find((tool) => tool.slug === slug);
  $("#toolDialogIcon").textContent = state.activeTool.icon;
  $("#toolDialogTitle").textContent = state.activeTool.name;
  const phaseOne = ["quiz-generator", "automated-grader", "slide-summarizer"].includes(slug);
  const originality = slug === "plagiarism-detector";
  const engagement = slug === "engagement-detector";
  $("#toolDialogDescription").textContent = phaseOne
    ? `${state.activeTool.description} This Phase 1 module uses the local GPU service when IALP is started with run-gpu.ps1.`
    : originality
      ? `${state.activeTool.description} Results are screening evidence only and always require teacher review.`
      : `${state.activeTool.description} Results update the course-scoped live student model.`;
  $("#toolInputLabel").textContent = originality ? "Submission text" : engagement ? "Optional reflection" : slug === "automated-grader" ? "Student answer to pre-score" : "Topic, question, or text";
  $("#toolInput").placeholder = originality ? "Paste the student's submission, or leave blank and upload it as the first file..." : slug === "automated-grader" ? "Paste the student's answer here..." : "Enter the course context for this tool...";
  $("#toolInputHint").textContent = originality ? "If text is blank, the first attachment is treated as the submission. Later attachments and uploaded course materials are comparison sources." : slug === "automated-grader" ? "Attach a reference answer, rubric, or relevant lecture. Without grading evidence, no pre-score will be issued." : "";
  $("#toolAttachmentHint").textContent = originality ? "First file = submission when the text box is blank. Additional files = reference sources. PDF, PPTX, or DOCX." : "Attach up to 5 PDF, PPTX, or DOCX files. Text is extracted securely and sent with your request.";
  $("#toolInput").value = "";
  $("#toolFiles").value = "";
  renderToolAttachments();
  $("#engagementCapture").classList.toggle("hidden", !engagement);
  $("#includeSnapshot").checked = false;
  state.engagementOpenedAt = engagement ? performance.now() : null;
  state.engagementFocusChanges = 0;
  $("#runToolBtn").innerHTML = phaseOne ? 'Generate output <span>✦</span>' : originality ? 'Check originality <span>✦</span>' : 'Run module <span>✦</span>';
  $("#toolResult").innerHTML = "";
  $("#toolResult").classList.add("hidden");
  $("#toolDialog").showModal();
}

function renderToolResult(slug, result, source) {
  if (result.presentation_original) {
    const translated = {...result};
    delete translated.presentation_original;
    return `<p class="result-note">${escapeHtml(result.presentation_notice || "Translated presentation; original lecture evidence is unchanged.")}</p><div ${result.presentation_language === "Arabic" ? 'lang="ar" dir="rtl"' : 'dir="auto"'}>${renderToolResult(slug, translated, source)}</div><details class="result-original"><summary>Original grounded English response</summary>${renderToolResult(slug, result.presentation_original, source)}</details>`;
  }
  const modelLabel = result.llm_model || result.model_version;
  const names = {"quiz-generator": "Quiz", "slide-summarizer": "Lecture summary", "automated-grader": "Answer review", "plagiarism-detector": "Originality screening", "path-recommender": "Learning path", "tutoring-chatbot": "Course answer", "adaptive-difficulty": "Practice adjustment", "engagement-detector": "Engagement reflection"};
  const unavailable = result.available === false;
  const limited = result.degraded || result.partial || String(source).startsWith("degraded") || result.grounded === false || (slug === "plagiarism-detector" && !result.reference_count) || (slug === "adaptive-difficulty" && !result.response_count) || (slug === "path-recommender" && !(result.recommendations || []).length);
  const status = unavailable ? "Unavailable" : limited ? "Limited" : result.requires_teacher_review ? "Review" : "Ready";
  const heading = `<div class="result-heading"><div><span>${escapeHtml(names[slug] || "AI result")}</span><small>${escapeHtml(modelLabel || source || "Local service")}</small></div><strong class="result-status result-status-${status.toLowerCase()}">${status}</strong></div>`;
  const note = (message) => message ? `<p class="result-warning">${escapeHtml(message)}</p>` : "";
  if (unavailable) return `${heading}<div class="result-content">${note(result.notice || "This model is unavailable. No result was produced.")}</div>`;
  if (slug === "quiz-generator" && Array.isArray(result.questions)) {
    const notice = note(result.notice);
    const questions = result.questions.map((question, index) => {
      const options = Array.isArray(question.options) && question.options.length
        ? `<ol class="result-options" type="A">${question.options.map((option) => `<li>${escapeHtml(option)}</li>`).join("")}</ol>`
        : "";
      const evidence = question.evidence_excerpt ? `<p><strong>Lecture evidence:</strong> ${escapeHtml(question.evidence_excerpt)}</p>` : "";
      const references = [...(question.source_refs || []), ...(question.source_sections || [])];
      const citation = references.length ? `<p class="result-muted">Source: ${escapeHtml(references.join(" · "))}</p>` : "";
      return `<article class="result-item"><div class="result-labels"><span>Question ${index + 1}</span><small>${escapeHtml(label(question.type || "question"))} · ${escapeHtml(label(question.bloom || "general"))}</small></div><h4>${escapeHtml(question.prompt || question.question)}</h4>${citation}${options}<details><summary>Show answer and rationale</summary><p><strong>Answer:</strong> ${escapeHtml(question.answer)}</p><p>${escapeHtml(question.rationale)}</p>${evidence}</details></article>`;
    }).join("");
    return `${heading}<div class="result-content">${notice}<p class="result-intro">${result.questions.length}${result.requested_count ? ` of ${result.requested_count}` : ""} question${result.questions.length === 1 ? "" : "s"} generated${result.grounded === false ? " without lecture evidence" : " from the available material"}. Review the answer, explanation and lecture evidence for each question.</p>${questions || '<p class="muted">No grounded questions could be generated. Attach relevant lecture material and retry.</p>'}</div>`;
  }
  if (slug === "slide-summarizer") {
    const sourceEvidence = (citation) => citation?.evidence_excerpt
      ? `<details><summary>Lecture evidence</summary><p>${escapeHtml(citation.evidence_excerpt)}</p><p class="result-muted">Source: ${escapeHtml([citation.source_ref, citation.source_section].filter(Boolean).join(" · "))}</p></details>` : "";
    const points = Array.isArray(result.key_points) ? `<ul>${result.key_points.map((point, index) => `<li>${escapeHtml(point)}${sourceEvidence((result.key_point_sources || []).find((citation) => citation.point_index === index))}</li>`).join("")}</ul>` : "";
    const cards = Array.isArray(result.study_cards) ? result.study_cards.map((card) => `<article class="result-item"><h4>${escapeHtml(card.question || card.front)}</h4><p>${escapeHtml(card.answer || card.back)}</p>${sourceEvidence(card)}</article>`).join("") : "";
    const sources = (result.sources || []).length ? `<p class="result-source-summary"><strong>Lectures used:</strong> ${escapeHtml(result.sources.join(" · "))}. Expand key-point evidence to check the supporting passage.</p>` : "";
    return `${heading}<div class="result-content">${note(result.notice)}<section class="result-primary"><h4>Summary</h4><p>${escapeHtml(result.summary || "No reliable summary was produced.")}</p></section>${sources}${points ? `<section class="result-secondary"><h4>Key points</h4>${points}</section>` : ""}${cards ? `<details class="result-expand"><summary>Study cards (${result.study_cards.length})</summary><div class="result-expand-body">${cards}</div></details>` : ""}</div>`;
  }
  if (slug === "automated-grader") {
    const rubric = Array.isArray(result.rubric_results) ? result.rubric_results.map((item) => `<article class="result-item"><div class="result-labels"><span>${escapeHtml(item.name || item.criterion)}</span><small>${escapeHtml(item.awarded_points)} / ${escapeHtml(item.max_points)}</small></div><p>${escapeHtml(item.feedback || item.evidence)}</p></article>`).join("") : "";
    return `${heading}<div class="result-content"><p class="review-notice">AI pre-score only. A teacher must verify the answer against the rubric before publishing a grade.</p><div class="grade-score"><strong>${escapeHtml(result.score)}</strong><span>/ ${escapeHtml(result.max_score)} proposed points</span></div><p>${escapeHtml(result.feedback)}</p>${rubric ? `<details class="result-expand"><summary>Rubric evidence (${result.rubric_results.length})</summary><div class="result-expand-body">${rubric}</div></details>` : ""}</div>`;
  }
  if (slug === "plagiarism-detector" && result.model_version) {
    const aiValue = result.ai_likelihood === null || result.ai_likelihood === undefined ? "Not assessed" : `${Math.round(result.ai_likelihood * 100)}%`;
    const matches = Array.isArray(result.matches) ? result.matches.map((match) => `<article class="result-item originality-match"><div class="result-labels"><span>${escapeHtml(match.source_name)}</span><small>${Math.round(match.similarity * 100)}% · ${escapeHtml(label(match.method))}</small></div><p><strong>Submission:</strong> ${escapeHtml(match.submission_excerpt)}</p><p><strong>Source:</strong> ${escapeHtml(match.source_excerpt)}</p></article>`).join("") : "";
    const hasSources = Number(result.reference_count) > 0;
    return `${heading}<div class="result-content">${!hasSources ? note("No comparison sources were available. Similarity cannot be assessed; add reference documents.") : ""}<div class="originality-metrics"><article><small>Matched against sources</small><strong>${hasSources ? `${escapeHtml(result.matched_text_percent)}%` : "Not assessed"}</strong></article><article><small>AI writing signal</small><strong>${escapeHtml(aiValue)}</strong></article><article><small>Sources checked</small><strong>${escapeHtml(result.reference_count)}</strong></article></div><p class="review-notice">Screening evidence only, not proof of plagiarism or AI authorship. Teacher review is required.</p>${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}${matches ? `<details class="result-expand"><summary>Matched passages (${result.matches.length})</summary><div class="result-expand-body">${matches}</div></details>` : hasSources ? '<p class="muted">No strong passage matches were found in the available references.</p>' : ""}</div>`;
  }
  if (slug === "path-recommender") {
    const items = (result.recommendations || []).map((item) => `<article class="result-item"><div class="result-labels"><span>#${item.rank} ${escapeHtml(item.concept)}</span><small>${Math.round(item.current_mastery * 100)}% mastery · ${item.estimated_minutes} min</small></div><p>${escapeHtml(item.rationale)}</p></article>`).join("");
    return `${heading}<div class="result-content">${note(result.notice)}${items || '<p>No course concepts or learning evidence are available yet. Upload lecture material and complete a practice activity first.</p>'}</div>`;
  }
  if (slug === "tutoring-chatbot") {
    const hints = (result.hints || []).map((hint) => `<li>${escapeHtml(hint)}</li>`).join("");
    const passages = (result.retrieved_passages || []).map((passage) => `<article class="result-item"><strong>${escapeHtml(passage.source_name)}</strong><p>${escapeHtml(passage.excerpt)}</p></article>`).join("");
    return `${heading}<div class="result-content">${result.grounded === false ? note("No supporting course passage was found. This is not a verified answer.") : ""}<section class="result-primary"><h4>${result.grounded === false ? "Response" : "Course-supported response"}</h4><p>${escapeHtml(result.answer)}</p></section>${hints ? `<details class="result-expand"><summary>Study hints</summary><ul>${hints}</ul></details>` : ""}${result.follow_up_question ? `<p class="result-next"><strong>Try next:</strong> ${escapeHtml(result.follow_up_question)}</p>` : ""}${passages ? `<details class="result-expand"><summary>Lecture evidence (${result.retrieved_passages.length})</summary><div class="result-expand-body">${passages}</div></details>` : ""}${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}</div>`;
  }
  if (slug === "adaptive-difficulty") {
    const next = result.next_item ? `<article class="result-item"><h4>Next activity</h4><p>${escapeHtml(result.next_item.prompt || result.next_item.item_id)}</p><small>Rasch difficulty ${Number(result.next_item.difficulty).toFixed(2)} · expected success ${Math.round(result.expected_success_probability * 100)}%</small></article>` : "";
    const assessed = Number(result.response_count) > 0;
    return `${heading}<div class="result-content">${!assessed ? note("Not assessed yet. Complete a published practice activity to estimate mastery.") : ""}<div class="originality-metrics"><article><small>Mastery estimate</small><strong>${assessed ? `${Math.round(result.mastery_probability * 100)}%` : "Not assessed"}</strong></article><article><small>Responses</small><strong>${escapeHtml(result.response_count || 0)}</strong></article><article><small>Next activity</small><strong>${result.next_item ? "Available" : "Not available"}</strong></article></div>${next}${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}</div>`;
  }
  if (slug === "engagement-detector") {
    return `${heading}<div class="result-content"><p class="review-notice">A study-session reflection, not a diagnosis or a measure of ability.</p><div class="originality-metrics"><article><small>Observed engagement</small><strong>${Math.round(result.engagement_index * 100)}%</strong></article><article><small>Signal</small><strong>${escapeHtml(label(result.status))}</strong></article><article><small>Confidence</small><strong>${Math.round(result.confidence * 100)}%</strong></article></div>${result.notice ? `<p class="result-muted">${escapeHtml(result.notice)}</p>` : ""}<details class="result-expand"><summary>How this was estimated</summary><p>Signals: ${escapeHtml((result.signals_used || []).join(", ") || "none")} · image retained: no</p></details></div>`;
  }
  return `${heading}<div class="result-content">${note(result.notice || "This result is not available in a readable format. Please try again or contact the course administrator.")}</div>`;
}

function renderToolAttachments() {
  const files = [...$("#toolFiles").files];
  $("#toolAttachmentList").innerHTML = files.length
    ? files.map((file) => `<span class="attachment-chip"><strong>${escapeHtml(file.name)}</strong><small>${formatBytes(file.size)}</small></span>`).join("")
    : '<span class="muted">No supporting documents selected.</span>';
}

async function loadCourses() {
  const token = state.token;
  const courses = await api("/api/courses");
  if (state.token !== token) return;
  state.courses = courses;
  renderCourseCards();
  $("#recentCourseList").innerHTML = state.courses.length
    ? state.courses.slice(0, 4).map((course, index) => `<button class="recent-course-card" type="button" data-course-open="${course.id}"><span class="course-banner theme-${index % 4}" aria-hidden="true"><span>${escapeHtml(course.code)}</span></span><span class="recent-course-copy"><strong>${escapeHtml(course.title)}</strong><small>${escapeHtml(course.code)} · ${escapeHtml(course.teacher_name)}</small></span></button>`).join("")
    : '<div class="empty-state">Your enrolled or assigned units will appear here.</div>';
  bindCourseOpenButtons();
  const options = state.courses.map((course) => `<option value="${course.id}">${escapeHtml(course.code)} · ${escapeHtml(course.title)}</option>`).join("");
  $("#materialCourse").innerHTML = options;
  $("#enrollmentCourse").innerHTML = options;
  $("#toolCourse").innerHTML = options;
  const previousChatCourse = $("#assistantCourse").value;
  $("#assistantCourse").innerHTML = options;
  if (state.courses.some((course) => String(course.id) === previousChatCourse)) $("#assistantCourse").value = previousChatCourse;
  $("#assistantPrompt").disabled = !state.courses.length || state.user.role === "advisor";
  $("#assistantSend").disabled = !state.courses.length || state.user.role === "advisor";
  await loadAssistantConversations();
  await loadAssistantMessages();
  await loadAssistantContext();
  $("#activityCourse").innerHTML = options;
  $("#courseworkCourse").innerHTML = `<option value="">All courses</option>${options}`;
  $("#calendarCourse").innerHTML = `<option value="">All courses</option>${options}`;
  renderCalendar();
}

function bindCourseOpenButtons() {
  $$('[data-course-open]').forEach((button) => { button.onclick = () => openCourse(Number(button.dataset.courseOpen)).catch((error) => toast(error.message, true)); });
}

function renderCourseCards() {
  const query = $("#courseSearch").value.trim().toLowerCase();
  const filter = $("#courseFilter").value;
  const sort = $("#courseSort").value;
  const courses = state.courses.filter((course) => (filter !== "with_students" || course.student_count > 0)
    && `${course.title} ${course.code} ${course.teacher_name}`.toLowerCase().includes(query));
  courses.sort((left, right) => String(left[sort === "code" ? "code" : "title"]).localeCompare(String(right[sort === "code" ? "code" : "title"])));
  $("#courseGrid").classList.toggle("list-view", $("#courseView").value === "list");
  $("#courseGrid").innerHTML = courses.length
    ? courses.map((course, index) => `<article class="course-card"><div class="course-banner theme-${index % 4}" aria-hidden="true"><span>${escapeHtml(course.code)}</span></div><div class="course-card-copy"><button class="course-title-link" type="button" data-course-open="${course.id}">${escapeHtml(course.title)} (${escapeHtml(course.code)})</button><p>${escapeHtml(course.teacher_name)} · ${course.student_count} student${course.student_count === 1 ? "" : "s"}</p><button class="course-open" type="button" data-course-open="${course.id}">Open unit <span aria-hidden="true">→</span></button></div></article>`).join("")
    : '<div class="empty-state">No courses match this view.</div>';
  bindCourseOpenButtons();
}

async function openCourse(courseId) {
  const course = state.courses.find((item) => item.id === courseId);
  if (!course) throw new Error("This unit is not available to your account");
  state.selectedCourseId = courseId;
  $("#courseDetailBreadcrumb").textContent = course.code;
  $("#courseDetailCode").textContent = course.code;
  $("#courseDetailTitle").textContent = course.title;
  $("#courseDetailDescription").textContent = course.description || "Unit learning space";
  $("#courseDetailTeacher").textContent = `Lecturer: ${course.teacher_name}`;
  await navigate("courseDetail");
}

async function loadCourseDetail() {
  const courseId = state.selectedCourseId;
  const token = state.token;
  if (!courseId) return;
  const [materials, activities] = await Promise.all([
    api(`/api/courses/${courseId}/materials`),
    api(`/api/activities?course_id=${courseId}`),
  ]);
  if (state.token !== token || state.selectedCourseId !== courseId) return;
  $("#courseDetailMaterials").innerHTML = materials.length
    ? materials.map((item) => `<div class="course-resource"><span class="material-icon">${escapeHtml(item.name.split(".").pop().toUpperCase())}</span><div><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(lectureReadingLabel(item))}</small>${studyMaterialActions(courseId, item)}</div><button class="secondary compact" type="button" data-course-download="${item.id}">Download</button></div>`).join("")
    : '<div class="empty-state">No lecture resources have been published for this unit.</div>';
  $("#courseDetailActivities").innerHTML = activities.length
    ? activities.map((item) => `<div class="course-resource"><span class="course-activity-icon">${escapeHtml(item.kind.slice(0, 1).toUpperCase())}</span><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(label(item.kind))} · Due ${escapeHtml(activityDueLabel(item.due_at))}</small></div><span class="deadline-status">${escapeHtml(activityStatusLabel(item.status))}</span></div>`).join("")
    : '<div class="empty-state">No activities have been scheduled for this unit.</div>';
  $$('[data-course-download]').forEach((button) => { button.onclick = () => downloadMaterial(courseId, button.dataset.courseDownload); });
}

async function loadAssistantPreference() {
  const token = state.token;
  const preference = await api("/api/assistant/preferences");
  if (state.token !== token) return;
  $("#assistantStyle").value = preference.response_style;
  $("#assistantLearningPreference").value = preference.learning_preference || "";
  $("#assistantMemoryEnabled").checked = preference.memory_enabled !== false;
  $("#assistantMemoryNotes").value = preference.memory_notes || "";
  $("#assistantLanguage").value = preference.language || "English";
  $("#assistantLevel").value = preference.explanation_level || "intermediate";
}

async function saveAssistantPreference() {
  await api("/api/assistant/preferences", { method: "PUT", body: JSON.stringify({
    response_style: $("#assistantStyle").value,
    learning_preference: $("#assistantLearningPreference").value.trim(),
    memory_enabled: $("#assistantMemoryEnabled").checked,
    memory_notes: $("#assistantMemoryNotes").value.trim(),
    language: $("#assistantLanguage").value,
    explanation_level: $("#assistantLevel").value,
  }) });
  toast("Learning preferences saved for your account");
}

function renderAssistantMessage(message) {
  const kind = message.role === "user" ? "You" : "IALP";
  const combined = Array.isArray(message.result?.outputs);
  const used = message.tool ? `<span class="assistant-tool-used">${combined ? "Summary + Quiz" : escapeHtml(label(message.tool))}${message.source && !combined ? ` · ${escapeHtml(message.source)}` : ""}</span>` : "";
  const visualNotes = (message.result?.visual_documents || []).filter((item) => item.visual_status && item.visual_status !== "not_needed").map((item) => `<p class="${item.visual_status === "complete" ? "result-note" : "result-warning"}">${escapeHtml(item.name)}: ${escapeHtml(item.visual_detail || item.visual_status)}</p>`).join("");
  const result = combined
    ? `<div class="assistant-result assistant-combined">${visualNotes}${message.result.outputs.map((item) => `<section class="assistant-combined-output" aria-label="${escapeHtml(label(item.tool))} result"><h4>${escapeHtml(label(item.tool))}</h4>${renderToolResult(item.tool, item.result, item.source)}</section>`).join("")}${(message.result.errors || []).map((item) => `<p class="result-warning"><strong>${escapeHtml(label(item.tool))}:</strong> ${escapeHtml(item.message)}</p>`).join("")}</div>`
    : message.result && message.tool ? `<div class="assistant-result">${visualNotes}${renderToolResult(message.tool, message.result, message.source || "local")}</div>` : "";
  const copy = message.role === "assistant" && Number.isInteger(message.id) ? `<button type="button" class="chat-copy-button" data-copy-message="${message.id}" aria-label="Copy response">Copy response</button>` : "";
  const quiz = message.tool === "quiz-generator" ? message.result : message.result?.outputs?.find(item => item.tool === "quiz-generator")?.result;
  const missing = (quiz?.requested_count || 0) - (quiz?.questions?.length || 0);
  const retry = quiz?.partial && missing > 0 && Number.isInteger(message.id) ? `<div class="quiz-retry"><p>${quiz.questions.length} of ${quiz.requested_count} questions passed validation. The remaining questions need repair or stronger lecture evidence.</p><button type="button" class="secondary compact" data-retry-quiz="${message.id}">Retry ${missing} remaining question${missing === 1 ? "" : "s"}</button><small>Accepted questions are preserved. A retry can still return fewer questions if evidence is insufficient.</small></div>` : "";
  return `<article class="assistant-message ${message.role === "user" ? "from-user" : "from-assistant"}"><div class="assistant-message-head"><strong>${kind}</strong>${used}</div><div class="assistant-message-body">${result ? "" : `<p>${escapeHtml(message.content)}</p>`}${result}${retry}</div>${copy}</article>`;
}

function renderAssistantHistory() {
  const filter = $("#assistantHistorySearch").value.toLocaleLowerCase();
  const chats = state.assistantConversations.filter(row => row.title.toLocaleLowerCase().includes(filter));
  $("#assistantHistory").innerHTML = chats.length ? chats.map(row => `<button type="button" class="chat-history-item" data-conversation="${escapeHtml(row.id)}" ${state.assistantBusy ? "disabled" : ""} ${row.id === state.assistantConversationId ? 'aria-current="page"' : ""}><strong>${escapeHtml(row.title)}</strong><small>${escapeHtml(new Date(row.updated_at).toLocaleDateString())}</small></button>`).join("") : '<p class="muted">No conversations yet.</p>';
  const active = state.assistantConversations.find(row => row.id === state.assistantConversationId);
  $("#assistantChatTitle").textContent = active?.title || "New chat";
  $("#assistantRenameChat").disabled = !active || state.assistantBusy;
  $("#assistantNewChat").disabled = state.assistantBusy || !state.courses.length || state.user?.role === "advisor";
}

async function loadAssistantConversations() {
  const course = $("#assistantCourse").value, token = state.token;
  if (!course || state.user?.role === "advisor") {
    state.assistantConversations = []; state.assistantConversationId = null; renderAssistantHistory(); return;
  }
  const rows = await api(`/api/assistant/conversations?course_id=${encodeURIComponent(course)}`);
  if (state.token !== token || $("#assistantCourse").value !== course) return;
  state.assistantConversations = rows;
  if (!rows.some(row => row.id === state.assistantConversationId)) state.assistantConversationId = rows[0]?.id || null;
  renderAssistantHistory();
}

async function createAssistantChat(clearDraft = true) {
  const course = $("#assistantCourse").value, token = state.token;
  if (!course || state.user?.role === "advisor") return;
  const row = await api("/api/assistant/conversations", {method: "POST", body: JSON.stringify({course_id: Number(course)})});
  if (state.token !== token || $("#assistantCourse").value !== course) return;
  state.assistantConversationId = row.id;
  state.assistantConversations.unshift(row);
  state.assistantMessages = [];
  if (clearDraft) { $("#assistantPrompt").value = ""; $("#assistantFiles").value = ""; }
  renderAssistantHistory();
  await Promise.all([loadAssistantMessages(), loadAssistantContext()]);
  $("#assistantPrompt").focus();
  return row.id;
}

async function copyAssistantOutput(message, button) {
  const text = formatChatOutput(message);
  try {
    let copied = false;
    try { if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); copied = true; } } catch {}
    if (!copied) {
      const focused = document.activeElement;
      const area = document.createElement("textarea");
      area.value = text; area.setAttribute("aria-label", "Copy response text");
      area.style.cssText = "position:fixed;left:-10000px;top:0";
      document.body.append(area); area.select();
      try { copied = document.execCommand("copy"); } finally { area.remove(); focused?.focus(); }
    }
    if (!copied) throw new Error("Clipboard access was blocked. Select the response text and copy it manually.");
    button.textContent = "Copied";
    setTimeout(() => { if (button.isConnected) button.textContent = "Copy response"; }, 2000);
  } catch (error) { toast(error.message, true); }
}

async function loadAssistantMessages() {
  const courseId = $("#assistantCourse").value;
  const token = state.token;
  const conversation = state.assistantConversationId;
  const feed = $("#assistantMessages");
  if (!courseId) {
    feed.innerHTML = '<div class="assistant-empty"><strong>No course selected</strong><span>Join or create a course to start a course-aware chat.</span></div>';
    return;
  }
  if (state.user.role === "advisor") {
    feed.innerHTML = '<div class="assistant-empty"><strong>Advisor workspace</strong><span>Use the dedicated risk and analytics controls below.</span></div>';
    return;
  }
  const messages = conversation ? await api(`/api/assistant/messages?course_id=${encodeURIComponent(courseId)}&conversation_id=${conversation}`) : [];
  if (state.token !== token || $("#assistantCourse").value !== courseId || state.assistantConversationId !== conversation) return;
  state.assistantMessages = messages;
  $("#assistantOlderMessages").classList.toggle("hidden", messages.length < 60);
  feed.innerHTML = messages.length ? messages.map(renderAssistantMessage).join("") : '<div class="assistant-empty"><strong>Start with your course.</strong><span>Type / to choose Quiz generator, Slide summarizer, or Socratic tutor, or ask naturally for automatic selection. Attach a PDF, PPTX, or DOCX when needed.</span></div>';
  if (messages.at(-1)?.tool === "assistant-combined") {
    feed.scrollTop = 0;
    const latest = feed.querySelector(".assistant-message:last-child");
    if (latest) feed.scrollTop += latest.getBoundingClientRect().top - feed.getBoundingClientRect().top - 12;
  } else {
    feed.scrollTop = feed.scrollHeight;
  }
}

function lectureReadingLabel(item) {
  if (item.status === "failed") return "Could not read this file; download the original or re-upload a readable copy.";
  const visual = {complete: "Diagram evidence extracted", partial: "Some diagram evidence missing", not_needed: "No image processing needed",
    unavailable: "Image understanding unavailable", failed: "Image processing failed", disabled: "Image processing disabled", unknown: "Diagram status not yet recorded"}[item.visual_status] || "Diagram status not yet recorded";
  const count = item.characters ?? item.extracted_characters;
  return `${count > 0 ? `${count.toLocaleString()} text characters read` : item.status === "ready" ? "Text indexed" : "Reading status not yet recorded"} · ${visual}${item.visual_detail ? ` · ${item.visual_detail}` : ""}`;
}

function studyMaterialActions(courseId, item) {
  if (item.status !== "ready" || state.user?.role === "advisor") return "";
  return `<div class="study-material-actions">${[["explain", "Explain this"], ["summary", "Summarize"], ["quiz", "Practice questions"]].map(([action, title]) => `<button type="button" class="secondary compact" data-study-material="${item.id}" data-study-course="${courseId}" data-study-action="${action}">${title}</button>`).join("")}</div>`;
}

function renderStudyHome(study) {
  $("#continueStudying").innerHTML = study.conversations.length ? study.conversations.map(item => `<button type="button" class="study-shortcut" data-resume-chat="${escapeHtml(item.id)}" data-study-course="${item.course_id}"><div><strong>${escapeHtml(item.title)}</strong><small>Resume your saved conversation and lecture context</small></div><span aria-hidden="true">→</span></button>`).join("") : '<p class="muted">Your saved study conversations will appear here. Start from a lecture in My courses.</p>';
  $("#recentLectureList").innerHTML = study.recent_lectures.length ? study.recent_lectures.map(item => `<div class="study-shortcut"><div><strong>${escapeHtml(item.name)}</strong><small>Opened ${escapeHtml(new Date(item.visited_at).toLocaleDateString())}</small></div><button type="button" class="secondary compact" data-study-material="${item.id}" data-study-course="${item.course_id}" data-study-action="explain">Study again</button></div>`).join("") : '<p class="muted">Lectures you download or study will appear here, saved privately to your account.</p>';
}

function renderDueSoon() {
  const now = Date.now(), week = now + 7 * 86400000;
  const items = state.calendarActivities.filter(item => item.is_published && new Date(item.due_at).getTime() <= week)
    .sort((a, b) => (new Date(a.due_at) < now) - (new Date(b.due_at) < now) || Math.abs(new Date(a.due_at) - now) - Math.abs(new Date(b.due_at) - now));
  $("#studyToday").innerHTML = items.length ? items.slice(0, 6).map(item => `<div class="study-shortcut"><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.course_code)} · ${escapeHtml(activityDueLabel(item.due_at))}</small></div><span class="deadline-status">${new Date(item.due_at) < now ? "Overdue date" : "Due this week"}</span><button type="button" class="text-button" data-course-open="${item.course_id}">Open course</button></div>`).join("") : '<p class="muted">No scheduled deadlines due this week. Open a lecture to continue studying.</p>';
  bindCourseOpenButtons();
}

async function openStudyMaterial(courseId, materialId, action) {
  if (state.assistantBusy) return toast("A study request is already running. You can keep browsing, or cancel it before starting another.", true);
  if (!state.courses.some(item => item.id === courseId)) return toast("This course is no longer available.", true);
  $("#assistantCourse").value = String(courseId);
  state.assistantConversationId = null;
  await createAssistantChat(true);
  await api(`/api/assistant/conversations/${state.assistantConversationId}/context`, {method: "PATCH", body: JSON.stringify({document_ids: [materialId]})});
  await api(`/api/courses/${courseId}/materials/${materialId}/visit`, {method: "POST"});
  await loadAssistantContext();
  await navigate("tools");
  $("#assistantPrompt").value = {summary: "/summary Explain the main concepts in this lecture in clear complete sentences", quiz: "/quiz Make 5 MCQ questions based only on this lecture", explain: "/tutor Explain the main concepts of this lecture with an example"}[action] || "/tutor Explain this lecture";
  $("#assistantForm").requestSubmit();
}

function renderAssistantAttachments() {
  const files = [...$("#assistantFiles").files];
  $("#assistantAttachmentList").innerHTML = files.map((file, index) => `<span class="attachment-chip"><strong>${escapeHtml(file.name)}</strong><small>${formatBytes(file.size)} · Pending read</small><button type="button" data-remove-attachment="${index}" aria-label="Remove ${escapeHtml(file.name)}">×</button></span>`).join("");
  const chatDocuments = state.assistantConversationDocuments || [];
  $("#assistantSavedContext").innerHTML = chatDocuments.length && !files.length
    ? `<strong>This chat’s attachments · no re-upload needed</strong><p>Follow-up requests use only these files. New attachments replace this context.</p><ul class="lecture-context-list">${chatDocuments.map(item => `<li class="lecture-context-row"><span><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(lectureReadingLabel(item))}</small></span><button type="button" class="text-button" data-remove-saved-attachment="${item.id}" aria-label="Remove ${escapeHtml(item.name)} from context">Remove</button></li>`).join("")}</ul><button type="button" class="text-button" data-reset-lecture-context>Use course lectures instead</button>`
    : renderSavedLectureContext(state.assistantDocuments || [], files.length > 0, state.assistantSelectedDocumentIds);
  const hint = `<p class="muted">PDF, PPTX, DOCX or TXT · up to ${state.assistantAttachmentLimits?.count || 5} files · ${state.assistantAttachmentLimits?.megabytes || 25} MB each. Reading and diagram status appear after processing.</p>`;
  $("#assistantSavedContext").insertAdjacentHTML("beforeend", hint);
}

function renderChatProgress(progress) {
  const stages = {queued: "Waiting for the PC", preparing: "Preparing evidence", reading: "Reading lectures",
    vision: "Understanding diagrams", generating: "Generating answers", checking: "Checking lecture support",
    cancelling: "Stopping safely", completed: "Tool result ready", failed: "Tool could not complete"};
  const step = {queued: -1, preparing: -1, reading: 0, vision: 1, generating: 2, checking: 3, completed: 3}[progress.stage];
  const steps = ["Read lectures", "Understand diagrams (if needed)", "Generate", "Check evidence"].map((name, index) => `<li ${index === step ? 'aria-current="step"' : ""}>${index + 1}. ${escapeHtml(name)}</li>`).join("");
  const tools = Object.entries(progress.tools || {}).map(([tool, status]) =>
    `<li><span>${escapeHtml(label(tool))}</span><small>${escapeHtml(stages[status] || status)}</small></li>`).join("");
  const outputs = (progress.outputs || []).map(item => `<section class="assistant-combined-output"><h4>${escapeHtml(label(item.tool))}</h4>${renderToolResult(item.tool, item.result, item.source)}</section>`).join("");
  return `<div class="chat-progress-status" role="status"><strong>${escapeHtml(stages[progress.stage] || "Working")}</strong><span data-progress-elapsed>${Math.floor(progress.elapsed_seconds || 0)}s elapsed</span><ol class="chat-progress-steps">${steps}</ol><p>${escapeHtml(progress.detail || "")}</p>${tools ? `<ul>${tools}</ul>` : ""}<small>You can browse courses while this runs. Results appear as each tool finishes; the final response is saved to your account.</small></div>${outputs}`;
}

function renderSavedLectureContext(documents, hasAttachments, selectedIds = null) {
  if (hasAttachments) return '<p>Attached files replace saved course material for this request. Remove attachments to reuse the course lectures.</p>';
  if (!documents.length) return '<p>No saved, processed lectures yet. Ask your lecturer to upload course material, or attach files to this request.</p>';
  const chosen = selectedIds ?? documents.slice(0, 5).map(item => item.id);
  return `<strong>Course lectures · no re-upload needed</strong><p>${selectedIds == null ? "Automatic: latest 5 readable lectures. Select specific lectures below to change this." : `${chosen.length} lecture(s) selected for this chat. Other lectures will not be added silently.`}</p><div class="lecture-context-list">${documents.map(item => `<label class="lecture-context-row"><input type="checkbox" data-context-document="${item.id}" ${chosen.includes(item.id) ? "checked" : ""}><span><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(lectureReadingLabel(item))}</small></span></label>`).join("")}</div><div class="button-row"><button type="button" class="secondary compact" data-save-lecture-context>Use selected lectures</button><button type="button" class="text-button" data-reset-lecture-context>Use latest lectures automatically</button></div>`;
}

async function loadAssistantContext() {
  const course = $("#assistantCourse").value;
  const token = state.token;
  const conversation = state.assistantConversationId;
  if (!course || state.user?.role === "advisor") { state.assistantDocuments = []; state.assistantConversationDocuments = []; renderAssistantAttachments(); return; }
  const context = await api(`/api/assistant/context?course_id=${encodeURIComponent(course)}${conversation ? `&conversation_id=${conversation}` : ""}`);
  if (state.token !== token || $("#assistantCourse").value !== course || state.assistantConversationId !== conversation) return;
  state.assistantDocuments = context.documents;
  state.assistantConversationDocuments = context.conversation_documents || [];
  state.assistantSelectedDocumentIds = context.selected_document_ids;
  state.assistantAttachmentLimits = context.attachment_limits;
  renderAssistantAttachments();
}

function hideChatCommandMenu() {
  $("#assistantCommandMenu").classList.add("hidden");
  $("#assistantPrompt").setAttribute("aria-expanded", "false");
  $("#assistantPrompt").removeAttribute("aria-activedescendant");
}

function updateChatCommandSelection() {
  $$("#assistantCommandMenu [data-chat-command]").forEach((button, index) => {
    button.classList.toggle("active", index === activeChatCommand);
    button.setAttribute("aria-selected", String(index === activeChatCommand));
  });
  const current = $$("#assistantCommandMenu [data-chat-command]")[activeChatCommand];
  if (current) $("#assistantPrompt").setAttribute("aria-activedescendant", current.id);
}

function chooseChatCommand(command) {
  const prompt = $("#assistantPrompt");
  const remaining = prompt.value.replace(/^\/[^\s]*/, "").trimStart();
  prompt.value = `${command} ${remaining}`;
  hideChatCommandMenu();
  prompt.focus();
  prompt.setSelectionRange(command.length + 1, command.length + 1);
}

function renderChatCommandMenu() {
  const prompt = $("#assistantPrompt");
  const match = prompt.value.match(/^\/([^\s]*)$/);
  if (!match || prompt.disabled) { hideChatCommandMenu(); return; }
  const query = match[1].toLowerCase();
  const matches = chatCommands.filter((item) => item.command.slice(1).startsWith(query) || item.name.toLowerCase().startsWith(query));
  const menu = $("#assistantCommandMenu");
  activeChatCommand = 0;
  menu.innerHTML = matches.length ? matches.map((item, index) => `<button type="button" id="chatCommandOption${index}" role="option" data-chat-command="${item.command}" aria-selected="${index === 0}"><span class="command-icon">${item.icon}</span><span><strong>${item.command} <small>${item.name}</small></strong><small>${item.description}</small></span></button>`).join("") : '<p>No chat tool matches. Use /quiz, /summary, or /tutor.</p>';
  menu.classList.remove("hidden");
  prompt.setAttribute("aria-expanded", "true");
  updateChatCommandSelection();
  $$("#assistantCommandMenu [data-chat-command]").forEach((button) => { button.onclick = () => chooseChatCommand(button.dataset.chatCommand); });
}

function activityDueLabel(value) {
  const due = new Date(value);
  const date = due.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  const time = due.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return `${date} · ${time}`;
}

function activityStatusLabel(status) {
  return { due_soon: "Due soon", overdue: "Overdue", upcoming: "Upcoming", draft: "Draft" }[status] || status;
}

function renderCalendar() {
  const month = state.calendarMonth;
  const year = month.getFullYear();
  const monthIndex = month.getMonth();
  $("#calendarMonthLabel").textContent = month.toLocaleDateString([], { month: "long", year: "numeric" });
  const selectedCourse = $("#calendarCourse").value;
  const activities = state.calendarActivities.filter((item) => item.is_published && (!selectedCourse || String(item.course_id) === selectedCourse));
  const firstDayOffset = (new Date(year, monthIndex, 1).getDay() + 1) % 7;
  const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();
  const cells = ['Sat', 'Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri'].map((day) => `<div class="calendar-weekday" role="columnheader">${day}</div>`);
  for (let index = 0; index < firstDayOffset; index += 1) cells.push('<div class="calendar-day calendar-blank" role="gridcell"></div>');
  for (let day = 1; day <= daysInMonth; day += 1) {
    const dayItems = activities.filter((item) => { const due = new Date(item.due_at); return due.getFullYear() === year && due.getMonth() === monthIndex && due.getDate() === day; });
    const today = new Date();
    const todayClass = today.getFullYear() === year && today.getMonth() === monthIndex && today.getDate() === day ? ' today' : '';
    cells.push(`<div class="calendar-day${todayClass}" role="gridcell"><span class="calendar-day-number">${day}</span>${dayItems.slice(0, 2).map((item) => `<button class="calendar-event" type="button" data-go="coursework" title="${escapeHtml(item.course_code)} · ${escapeHtml(item.title)}">${escapeHtml(item.title)}</button>`).join('')}${dayItems.length > 2 ? `<span class="calendar-more">+${dayItems.length - 2} more</span>` : ''}</div>`);
  }
  while ((cells.length - 7) % 7) cells.push('<div class="calendar-day calendar-blank" role="gridcell"></div>');
  $("#calendarGrid").innerHTML = cells.join('');
  $$('#calendarGrid [data-go]').forEach((button) => { button.onclick = () => navigate(button.dataset.go); });
}

function renderTimeline() {
  const query = $("#timelineSearch").value.trim().toLowerCase();
  const range = $("#timelineRange").value;
  const now = new Date();
  const deadline = new Date(now);
  deadline.setDate(deadline.getDate() + Number(range));
  const items = state.calendarActivities.filter((item) => item.is_published && new Date(item.due_at) >= now
    && (range === 'all' || new Date(item.due_at) <= deadline)
    && `${item.title} ${item.course_code}`.toLowerCase().includes(query))
    .sort((left, right) => new Date(left.due_at) - new Date(right.due_at));
  $("#upcomingActivities").innerHTML = items.length
    ? items.slice(0, 8).map((item) => `<div class="deadline-row"><span class="deadline-date"><strong>${new Date(item.due_at).getDate()}</strong><small>${new Date(item.due_at).toLocaleDateString([], { month: "short" })}</small></span><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.course_code)} · ${escapeHtml(activityDueLabel(item.due_at))}</small></div><span class="activity-type">${escapeHtml(item.kind)}</span></div>`).join("")
    : '<div class="empty-state">No upcoming activities match this view.</div>';
}

async function loadActivities() {
  const selectedCourse = $("#courseworkCourse").value;
  const token = state.token;
  const activities = await api("/api/activities");
  if (state.token !== token || $("#courseworkCourse").value !== selectedCourse) return;
  state.calendarActivities = activities;
  state.activities = selectedCourse ? activities.filter((item) => String(item.course_id) === selectedCourse) : activities;
  renderCalendar();
  renderTimeline();
  renderDueSoon();
  $("#courseworkSummary").innerHTML = `<span><strong>${state.activities.length}</strong> items</span><span><strong>${state.activities.filter((item) => item.status === "due_soon").length}</strong> due soon</span><span><strong>${state.activities.filter((item) => item.status === "overdue").length}</strong> overdue</span>`;
  $("#courseworkList").innerHTML = state.activities.length
    ? state.activities.map((item) => `<article class="coursework-card status-${item.status}"><div class="coursework-kind"><span>${escapeHtml(item.kind.slice(0, 1).toUpperCase())}</span></div><div class="coursework-body"><div class="coursework-heading"><div><span class="course-code">${escapeHtml(item.course_code)}</span><span class="deadline-status">${escapeHtml(activityStatusLabel(item.status))}</span></div><time>${escapeHtml(activityDueLabel(item.due_at))}</time></div><h4>${escapeHtml(item.title)}</h4><p>${escapeHtml(item.description || "No additional instructions.")}</p><div class="coursework-meta"><span>${escapeHtml(label(item.kind))}</span>${item.max_points === null ? "" : `<span>${escapeHtml(item.max_points)} points</span>`}<span>Posted by ${escapeHtml(item.created_by)}</span></div></div>${["admin", "teacher"].includes(state.user.role) ? `<button class="danger-link archive-activity" data-archive-activity="${item.id}" aria-label="Archive ${escapeHtml(item.title)}">Archive</button>` : ""}</article>`).join("")
    : '<div class="panel empty-state">No coursework has been scheduled for this course.</div>';
  $$('[data-archive-activity]').forEach((button) => { button.onclick = () => archiveActivity(button.dataset.archiveActivity); });
}

async function archiveActivity(activityId) {
  try {
    await api(`/api/activities/${activityId}`, { method: "DELETE" });
    toast("Coursework archived");
    await loadActivities();
  } catch (error) { toast(error.message, true); }
}

async function loadPeople() {
  const token = state.token;
  const people = await api("/api/users");
  if (state.token !== token) return;
  state.people = people;
  $("#peopleTable").innerHTML = state.people.map((person) => `<tr><td><div class="person-cell"><span class="avatar">${escapeHtml(initials(person.full_name))}</span><div><strong>${escapeHtml(person.full_name)}</strong><br><small class="muted">${escapeHtml(person.email)}${person.username ? ` · ${escapeHtml(person.username)}` : ""}</small></div></div></td><td><span class="role-pill">${escapeHtml(person.role)}</span></td><td class="${person.is_active ? "status-active" : "muted"}">${person.is_active ? "● Active" : "○ Disabled"}</td><td>${person.role === "admin" ? "Site administration" : person.role === "teacher" ? "Assigned units" : person.role === "advisor" ? "Assigned students" : "Enrolled units"}</td></tr>`).join("");
  const students = state.people.filter((person) => person.role === "student" && person.is_active);
  const advisors = state.people.filter((person) => person.role === "advisor" && person.is_active);
  $("#advisorSelect").innerHTML = advisors.length
    ? advisors.map((advisor) => `<option value="${advisor.id}">${escapeHtml(advisor.full_name)} · ${escapeHtml(advisor.email)}</option>`).join("")
    : '<option value="">No active advisor accounts</option>';
  $("#advisorStudentSelect").innerHTML = students.length
    ? students.map((student) => `<option value="${student.id}">${escapeHtml(student.full_name)} · ${escapeHtml(student.email)}</option>`).join("")
    : '<option value="">No active student accounts</option>';
  const hint = $("#advisorAssignmentHint");
  hint.textContent = !advisors.length ? "Create an active person with the Academic advisor role first." : !students.length ? "Create an active student first." : "Choose one advisor and one student.";
  $("#advisorForm button[type='submit']").disabled = !advisors.length || !students.length;
}

async function loadMaterials() {
  const courseId = $("#materialCourse").value;
  const token = state.token;
  if (!courseId) {
    $("#materialList").innerHTML = '<div class="empty-state">No course selected.</div>';
    return;
  }
  const materials = await api(`/api/courses/${courseId}/materials`);
  if (state.token !== token || $("#materialCourse").value !== courseId) return;
  $("#materialList").innerHTML = materials.length
    ? materials.map((material) => `<div class="material-row"><span class="material-icon">${escapeHtml(material.name.split(".").pop().toUpperCase())}</span><div><strong>${escapeHtml(material.name)}</strong><small>${formatBytes(material.size_bytes)} · ${escapeHtml(lectureReadingLabel(material))}</small>${studyMaterialActions(courseId, material)}</div><div class="row-actions"><button class="secondary compact" data-download="${material.id}">Download</button>${["admin", "teacher"].includes(state.user.role) ? `<button class="danger-link" data-archive="${material.id}">Archive</button>` : ""}</div></div>`).join("")
    : '<div class="empty-state">No course materials have been uploaded.</div>';
  $$('[data-download]').forEach((button) => { button.onclick = () => downloadMaterial(courseId, button.dataset.download); });
  $$('[data-archive]').forEach((button) => { button.onclick = () => archiveMaterial(courseId, button.dataset.archive); });
}

async function searchKnowledge() {
  const courseId = $("#materialCourse").value;
  const query = $("#knowledgeQuery").value.trim();
  if (!courseId || query.length < 2) return toast("Choose a course and enter at least two characters", true);
  const data = await api(`/api/knowledge/search?course_id=${encodeURIComponent(courseId)}&q=${encodeURIComponent(query)}`);
  const results = $("#knowledgeResults");
  results.classList.remove("hidden");
  results.innerHTML = data.items.length
    ? data.items.map((item) => `<div class="activity-item"><span class="material-icon">TXT</span><div><strong>${escapeHtml(item.document_name)}</strong><small>${escapeHtml(item.text)}</small></div></div>`).join("")
    : '<div class="empty-state">No matching lecture content was found.</div>';
}

async function uploadMaterial() {
  const courseId = $("#materialCourse").value;
  const file = $("#materialFile").files[0];
  if (!courseId || !file) return toast("Choose a course and a file", true);
  const data = new FormData();
  data.append("file", file);
  const response = await fetch(`/api/courses/${courseId}/materials`, { method: "POST", headers: authHeaders(), body: data });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || "Upload failed");
  }
  $("#materialFile").value = "";
  toast("Material uploaded safely");
  await loadMaterials();
}

async function downloadMaterial(courseId, materialId) {
  try {
    const response = await fetch(`/api/courses/${courseId}/materials/${materialId}/download`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Download failed");
    const blob = await response.blob();
    const disposition = response.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = match ? match[1] : "course-material";
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (error) { toast(error.message, true); }
}

async function archiveMaterial(courseId, materialId) {
  try {
    await api(`/api/courses/${courseId}/materials/${materialId}`, { method: "DELETE" });
    toast("Material archived");
    await loadMaterials();
  } catch (error) { toast(error.message, true); }
}

async function loadEnrollments() {
  const courseId = $("#enrollmentCourse").value;
  const token = state.token;
  if (!courseId) return;
  const students = await api(`/api/courses/${courseId}/students`);
  if (state.token !== token || $("#enrollmentCourse").value !== courseId) return;
  $("#enrollmentList").innerHTML = students.length
    ? students.map((student) => `<div class="activity-item"><span class="avatar">${escapeHtml(initials(student.full_name))}</span><div><strong>${escapeHtml(student.full_name)}</strong><small>${escapeHtml(student.email)}</small></div><button class="danger-link" data-remove-student="${student.id}">Remove</button></div>`).join("")
    : '<div class="empty-state">No students enrolled in this course.</div>';
  $$('[data-remove-student]').forEach((button) => { button.onclick = async () => { await api(`/api/courses/${courseId}/students/${button.dataset.removeStudent}`, { method: "DELETE" }); toast("Student removed"); await Promise.all([loadEnrollments(), loadCourses(), loadOverview()]); }; });
}

async function loadAnalytics() {
  if (state.user.role === "student") return;
  const token = state.token;
  const role = state.user.role;
  const data = await api("/api/analytics/students");
  const institutional = ["admin", "teacher"].includes(role) ? await api("/api/analytics/institutional") : null;
  if (state.token !== token) return;
  const averageRisk = data.summary.average_risk === null ? "Restricted" : `${Math.round(data.summary.average_risk * 100)}%`;
  $("#analyticsSummary").innerHTML = `<article class="metric-card"><span><i></i>Students</span><strong>${data.summary.total}</strong></article><article class="metric-card"><span><i></i>High risk</span><strong>${role === "advisor" ? data.summary.high_risk : "Restricted"}</strong></article><article class="metric-card"><span><i></i>Average risk</span><strong>${averageRisk}</strong></article>`;
  $("#analyticsTable").innerHTML = data.students.map((student) => {
    const factors = Array.isArray(student.top_factors) && student.top_factors.length
      ? student.top_factors.slice(0, 2).map((factor) => `<small class="risk-factor">${escapeHtml(factor.label)}: ${factor.direction === "increases_risk" ? "raises" : "reduces"} estimate</small>`).join("")
      : '<small class="muted">No model assessment yet</small>';
    const action = role === "advisor" ? `<button class="secondary compact" data-assess-risk="${student.student_id}" data-student-name="${escapeHtml(student.name)}">Assess</button>` : '<span class="muted">Restricted</span>';
    return `<tr><td><strong>${escapeHtml(student.name)}</strong><br><small class="muted">${escapeHtml(student.email)}</small></td><td><span class="role-pill risk-${student.risk_level}">${escapeHtml(student.risk_level)}</span>${student.risk === null ? "" : `<br><small>${Math.round(student.risk * 100)}%</small>`}</td><td>${Math.round(student.engagement * 100)}%</td><td><div class="risk-factors">${factors}</div></td><td>${action}</td></tr>`;
  }).join("");
  const panel = $("#institutionalAnalytics");
  panel.classList.toggle("hidden", !institutional);
  if (institutional) {
    const mastery = institutional.topic_mastery.length
      ? institutional.topic_mastery.slice(0, 8).map((item) => `<div class="activity-item"><div><strong>${escapeHtml(item.concept)}</strong><small>${item.learners} learner${item.learners === 1 ? "" : "s"}</small></div><span>${Math.round(item.average_mastery * 100)}%</span></div>`).join("")
      : '<div class="empty-state">Mastery evidence appears after adaptive practice responses.</div>';
    const experiments = Object.entries(institutional.path_experiment).map(([variant, count]) => `${escapeHtml(label(variant))}: ${count}`).join(" · ") || "No assignments yet";
    panel.innerHTML = `<div class="panel-head"><div><p class="eyebrow accent">INSTITUTIONAL FEEDBACK LOOP</p><h3>Course mastery and experiments</h3></div><small>${escapeHtml(experiments)}</small></div><div class="activity-list">${mastery}</div>`;
  }
  $$('[data-assess-risk]').forEach((button) => {
    button.onclick = () => {
      state.activeRiskStudent = Number(button.dataset.assessRisk);
      $("#riskStudentName").textContent = `Assess ${button.dataset.studentName}`;
      $("#riskResult").classList.add("hidden");
      $("#riskDialog").showModal();
    };
  });
}

async function loadAudit() {
  if (state.user.role !== "admin") return;
  const token = state.token;
  const data = await api("/api/audit-logs?limit=100");
  if (state.token !== token) return;
  $("#auditTable").innerHTML = data.items.map((item) => `<tr><td>${new Date(item.created_at).toLocaleString()}</td><td><strong>${escapeHtml(item.action)}</strong></td><td>${item.actor_id ?? "System"}</td><td>${escapeHtml(item.target_type)} ${escapeHtml(item.target_id || "")}</td></tr>`).join("");
}

async function loadPrivacy() {
  if (state.user.role !== "student") return;
  const token = state.token;
  const profile = await api("/api/dashboard/student-profile");
  if (state.token !== token) return;
  $("#consentToggle").checked = Boolean(profile.webcam_consent);
}

async function navigate(page) {
  const pageTitles = {
    overview: "Dashboard",
    tools: "AI study support",
    courses: "My courses",
    courseDetail: state.courses.find((item) => item.id === state.selectedCourseId)?.title || "Unit",
    coursework: "Timeline",
    materials: "Course resources",
    people: state.user.role === "admin" ? "Site users" : "Participants",
    analytics: "Student support",
    audit: "Site administration",
    privacy: "Privacy",
  };
  $$(".page").forEach((element) => element.classList.remove("active"));
  $(`#${page}Page`).classList.add("active");
  $$(".nav-item[data-page]").forEach((element) => element.classList.toggle("active", element.dataset.page === page));
  $("#pageTitle").textContent = pageTitles[page] || page;
  $("#pageKicker").textContent = page === "courseDetail" ? "MY COURSES / UNIT" : page === "overview" ? "DASHBOARD" : "ACADEMIC WORKSPACE";
  $(".sidebar").classList.remove("open");
  $("#menuBtn").setAttribute("aria-expanded", "false");
  if (page === "courseDetail") await loadCourseDetail();
  if (page === "materials") await loadMaterials();
  if (page === "coursework") await loadActivities();
  if (page === "people") await loadPeople();
  if (page === "analytics") await loadAnalytics();
  if (page === "audit") await loadAudit();
  if (page === "privacy") await loadPrivacy();
}

$("#loginForm").onsubmit = async (event) => {
  event.preventDefault();
  $("#loginError").textContent = "";
  try { await login($("#email").value, $("#password").value); } catch (error) { $("#loginError").textContent = error.message; }
};

$$('[data-demo]').forEach((button) => { button.onclick = () => { [$("#email").value, $("#password").value] = demo[button.dataset.demo]; }; });
$("#logoutBtn").onclick = async () => { try { await api("/api/auth/logout", { method: "POST" }); } finally { logout(); } };
$$(".nav-item[data-page]").forEach((button) => { button.onclick = () => navigate(button.dataset.page); });
$$('[data-go]').forEach((button) => { button.onclick = () => navigate(button.dataset.go); });
$("#assistantCourse").onchange = async () => {
  state.assistantConversationId = null; state.assistantMessages = []; state.assistantConversationDocuments = [];
  $("#assistantFiles").value = ""; $("#assistantPrompt").value = "";
  try { await loadAssistantConversations(); await Promise.all([loadAssistantMessages(), loadAssistantContext()]); } catch (error) { toast(error.message, true); }
};
const specializedToolsMedia = window.matchMedia("(max-width: 1100px)");
setSpecializedToolsExpanded(!specializedToolsMedia.matches);
specializedToolsMedia.addEventListener("change", event => setSpecializedToolsExpanded(!event.matches));
$("#specializedToolsToggle").onclick = () => setSpecializedToolsExpanded($("#specializedToolsToggle").getAttribute("aria-expanded") !== "true");
$("#assistantHistorySearch").oninput = renderAssistantHistory;
$("#assistantHistory").onclick = async event => {
  const button = event.target.closest("[data-conversation]");
  if (!button || state.assistantBusy) return;
  state.assistantConversationId = button.dataset.conversation;
  $("#assistantFiles").value = ""; $("#assistantPrompt").value = "";
  renderAssistantHistory();
  try { await Promise.all([loadAssistantMessages(), loadAssistantContext()]); } catch (error) { toast(error.message, true); }
};
$("#assistantNewChat").onclick = async () => {
  if (state.assistantBusy) return;
  state.assistantBusy = true; renderAssistantHistory();
  try { await createAssistantChat(); } catch (error) { toast(error.message, true); }
  finally { state.assistantBusy = false; renderAssistantHistory(); }
};
$("#assistantRenameChat").onclick = async () => {
  const chat = state.assistantConversations.find(row => row.id === state.assistantConversationId);
  if (!chat || state.assistantBusy) return;
  const title = window.prompt("Conversation name", chat.title);
  if (!title?.trim()) return;
  const token = state.token;
  try { const row = await api(`/api/assistant/conversations/${chat.id}`, {method: "PATCH", body: JSON.stringify({title: title.trim().slice(0, 100)})});
    if (state.token === token) { Object.assign(chat, row); renderAssistantHistory(); }
  } catch (error) { toast(error.message, true); }
};
$("#assistantMessages").onclick = event => {
  const retry = event.target.closest("[data-retry-quiz]");
  if (retry) {
    if (state.assistantBusy) return toast("Wait for the active request or cancel it first.", true);
    state.assistantRetryMessageId = Number(retry.dataset.retryQuiz);
    $("#assistantFiles").value = "";
    $("#assistantPrompt").value = "/quiz Complete only the remaining questions using this lecture context";
    $("#assistantForm").requestSubmit();
    return;
  }
  const button = event.target.closest("[data-copy-message]");
  const message = button && state.assistantMessages.find(row => row.id === Number(button.dataset.copyMessage));
  if (message) copyAssistantOutput(message, button);
};
$("#assistantOlderMessages").onclick = async () => {
  const conversation = state.assistantConversationId, token = state.token;
  const first = state.assistantMessages[0];
  if (!conversation || !first || state.assistantBusy) return;
  try {
    const rows = await api(`/api/assistant/messages?course_id=${$("#assistantCourse").value}&conversation_id=${conversation}&before_id=${first.id}`);
    if (state.token !== token || state.assistantConversationId !== conversation) return;
    state.assistantMessages = [...rows, ...state.assistantMessages];
    const feed = $("#assistantMessages"), previousHeight = feed.scrollHeight;
    feed.insertAdjacentHTML("afterbegin", rows.map(renderAssistantMessage).join(""));
    feed.scrollTop += feed.scrollHeight - previousHeight;
    $("#assistantOlderMessages").classList.toggle("hidden", rows.length < 60);
  } catch (error) { toast(error.message, true); }
};
$("#assistantSaveMemory").onclick = () => saveAssistantPreference().catch(error => toast(error.message, true));
$("#assistantMemoryEnabled").onchange = () => saveAssistantPreference().catch(error => toast(error.message, true));
$("#assistantClearMemory").onclick = () => { $("#assistantMemoryNotes").value = ""; saveAssistantPreference().catch(error => toast(error.message, true)); };
$("#assistantLanguage").onchange = () => saveAssistantPreference().catch(error => toast(error.message, true));
$("#assistantLevel").onchange = () => saveAssistantPreference().catch(error => toast(error.message, true));
$("#assistantAttachmentList").onclick = event => {
  const button = event.target.closest("[data-remove-attachment]");
  if (!button || state.assistantBusy) return;
  const files = new DataTransfer();
  [...$("#assistantFiles").files].forEach((file, index) => { if (index !== Number(button.dataset.removeAttachment)) files.items.add(file); });
  $("#assistantFiles").files = files.files;
  renderAssistantAttachments();
};
$("#assistantSavedContext").onclick = async event => {
  if (state.assistantBusy) return;
  const save = event.target.closest("[data-save-lecture-context]"), reset = event.target.closest("[data-reset-lecture-context]"), remove = event.target.closest("[data-remove-saved-attachment]");
  if (!save && !reset && !remove) return;
  try {
    let body;
    if (remove) body = {attachment_ids: state.assistantConversationDocuments.filter(item => item.id !== Number(remove.dataset.removeSavedAttachment)).map(item => item.id)};
    else body = {document_ids: reset ? null : $$('[data-context-document]:checked').map(input => Number(input.dataset.contextDocument))};
    if (body.document_ids?.length > 5) return toast("Select up to 5 lectures per request.", true);
    if (!state.assistantConversationId) await createAssistantChat(false);
    await api(`/api/assistant/conversations/${state.assistantConversationId}/context`, {method: "PATCH", body: JSON.stringify(body)});
    await loadAssistantContext();
    toast("Lecture context updated for this chat");
  } catch (error) { toast(error.message, true); }
};
$("#assistantCancel").onclick = async () => {
  if (!state.assistantTaskId) return;
  $("#assistantCancel").disabled = true;
  try {
    await api(`/api/web/tasks/${state.assistantTaskId}/cancel`, {method: "POST"});
    $("#assistantCancel").textContent = "Stopping safely…";
  } catch (error) { $("#assistantCancel").disabled = false; toast(error.message, true); }
};
document.addEventListener("click", event => {
  const study = event.target.closest("[data-study-material]");
  if (study) openStudyMaterial(Number(study.dataset.studyCourse), Number(study.dataset.studyMaterial), study.dataset.studyAction).catch(error => toast(error.message, true));
  const resume = event.target.closest("[data-resume-chat]");
  if (resume) (async () => {
    if (state.assistantBusy) return toast("Finish or cancel the active request before switching chats.", true);
    $("#assistantCourse").value = resume.dataset.studyCourse;
    state.assistantConversationId = resume.dataset.resumeChat;
    $("#assistantFiles").value = ""; $("#assistantPrompt").value = "";
    await loadAssistantConversations(); await loadAssistantMessages(); await loadAssistantContext(); await navigate("tools");
  })().catch(error => toast(error.message, true));
  if (event.target.closest("[data-retry-backend]")) checkBackendAvailability();
});
['#courseSearch', '#courseFilter', '#courseSort', '#courseView'].forEach((selector) => { $(selector).oninput = renderCourseCards; });
$("#calendarCourse").onchange = renderCalendar;
$("#calendarPrevious").onclick = () => { state.calendarMonth = new Date(state.calendarMonth.getFullYear(), state.calendarMonth.getMonth() - 1, 1); renderCalendar(); };
$("#calendarNext").onclick = () => { state.calendarMonth = new Date(state.calendarMonth.getFullYear(), state.calendarMonth.getMonth() + 1, 1); renderCalendar(); };
$("#timelineRange").onchange = renderTimeline;
$("#timelineSearch").oninput = renderTimeline;
$("#assistantStyle").onchange = async () => {
  try { await saveAssistantPreference(); } catch (error) { toast(error.message, true); }
};
$("#assistantLearningPreference").onchange = async () => {
  try { await saveAssistantPreference(); } catch (error) { toast(error.message, true); }
};
$("#assistantFiles").onchange = renderAssistantAttachments;
$("#assistantPrompt").oninput = renderChatCommandMenu;
$("#assistantPrompt").onkeydown = (event) => {
  const choices = $$("#assistantCommandMenu [data-chat-command]");
  if (!$("#assistantCommandMenu").classList.contains("hidden")) {
    if (event.key === "Escape") { event.preventDefault(); hideChatCommandMenu(); return; }
    if (choices.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      activeChatCommand = (activeChatCommand + (event.key === "ArrowDown" ? 1 : -1) + choices.length) % choices.length;
      updateChatCommandSelection();
      return;
    }
    if (choices.length && event.key === "Enter" && !event.ctrlKey && !event.metaKey) {
      event.preventDefault(); chooseChatCommand(choices[activeChatCommand].dataset.chatCommand); return;
    }
  }
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); $("#assistantForm").requestSubmit(); }
};
$("#assistantForm").onsubmit = async (event) => {
  event.preventDefault();
  hideChatCommandMenu();
  const prompt = $("#assistantPrompt").value.trim();
  const courseId = Number($("#assistantCourse").value);
  if (state.assistantBusy) return;
  if (state.backendAvailable === false) return toast("The PC backend is offline. Reconnect it before sending a request.", true);
  if (prompt.length < 2 || !courseId) return toast("Choose a course and enter a message", true);
  const button = $("#assistantSend");
  button.disabled = true;
  button.textContent = "Working…";
  const requestToken = state.token;
  const retryMessageId = state.assistantRetryMessageId;
  state.assistantBusy = true;
  $("#assistantCourse").disabled = true;
  $("#assistantFiles").disabled = true;
  $("#assistantCancel").classList.remove("hidden");
  $("#assistantCancel").disabled = true;
  $("#assistantCancel").textContent = "Cancel request";
  renderAssistantHistory();
  let conversationId = state.assistantConversationId;
  try { if (!conversationId) conversationId = await createAssistantChat(false); }
  catch (error) { state.assistantBusy = false; button.disabled = state.backendAvailable === false; button.innerHTML = 'Send <span>→</span>'; $("#assistantCourse").disabled = false; $("#assistantFiles").disabled = false; $("#assistantCancel").classList.add("hidden"); renderAssistantHistory(); toast(error.message, true); return; }
  if (state.token !== requestToken || !conversationId) return;
  const feed = $("#assistantMessages");
  feed.querySelector(".assistant-empty")?.remove();
  feed.insertAdjacentHTML("beforeend", renderAssistantMessage({role: "user", content: prompt}));
  const pending = document.createElement("article");
  pending.className = "assistant-message from-assistant assistant-pending";
  pending.innerHTML = `<div class="assistant-message-head"><strong>IALP</strong><span class="assistant-tool-used">Working</span></div><div class="assistant-message-body">${renderChatProgress({stage: "preparing", detail: "Sending request to the PC; attachments may take a moment", tools: {}, outputs: []})}</div>`;
  feed.append(pending);
  feed.scrollTop = feed.scrollHeight;
  let lastProgress = "";
  const onProgress = (progress) => {
    if (state.token !== requestToken || Number($("#assistantCourse").value) !== courseId || !pending.isConnected) return;
    const signature = JSON.stringify({...progress, elapsed_seconds: 0});
    if (signature !== lastProgress) {
      pending.querySelector(".assistant-message-body").innerHTML = renderChatProgress(progress);
      lastProgress = signature;
    } else {
      pending.querySelector("[data-progress-elapsed]").textContent = `${Math.floor(progress.elapsed_seconds || 0)}s elapsed`;
    }
  };
  const onTask = id => { if (state.token === requestToken) { state.assistantTaskId = id; $("#assistantCancel").disabled = false; } };
  $("#assistantCourse").disabled = true;
  $("#assistantFiles").disabled = true;
  try {
    const files = [...$("#assistantFiles").files];
    if (files.length) {
      const form = new FormData();
      form.append("course_id", String(courseId));
      form.append("prompt", prompt);
      form.append("conversation_id", conversationId);
      files.forEach((file) => form.append("files", file));
      const response = await aiFetch("/api/assistant/messages-with-attachments", { method: "POST", headers: authHeaders(), body: form, onProgress, onTask });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "The assistant could not use these files");
      }
    } else {
      await api("/api/assistant/messages", { method: "POST", body: JSON.stringify({ course_id: courseId, conversation_id: conversationId, prompt, retry_message_id: retryMessageId }), onProgress, onTask });
    }
    if (state.token !== requestToken) return;
    $("#assistantPrompt").value = "";
    $("#assistantFiles").value = "";
    renderAssistantAttachments();
    await loadAssistantMessages();
    await Promise.all([loadAssistantConversations(), loadAssistantContext(), loadAssistantPreference()]);
    await loadOverview();
  } catch (error) {
    if (state.token !== requestToken) return;
    pending.remove();
    const cancelled = /cancelled/i.test(error.message);
    toast(error.message, !cancelled);
    const feed = $("#assistantMessages");
    feed.querySelector(".assistant-empty")?.remove();
    feed.insertAdjacentHTML("beforeend", `<article class="assistant-message from-assistant"><div class="assistant-message-head"><strong>IALP</strong><span class="assistant-tool-used">${cancelled ? "Cancelled" : "Could not complete"}</span></div><div class="assistant-message-body"><p>${escapeHtml(error.message)}</p></div></article>`);
    feed.scrollTop = feed.scrollHeight;
  } finally {
    if (state.token === requestToken) {
      state.assistantBusy = false;
      state.assistantTaskId = null;
      state.assistantRetryMessageId = null;
      $("#assistantCancel").classList.add("hidden");
      renderAssistantHistory();
      button.disabled = !state.courses.length || state.backendAvailable === false;
      button.innerHTML = 'Send <span>→</span>';
      $("#assistantCourse").disabled = false;
      $("#assistantFiles").disabled = false;
    }
  }
};
$("#menuBtn").onclick = () => { const open = $(".sidebar").classList.toggle("open"); $("#menuBtn").setAttribute("aria-expanded", String(open)); };
document.addEventListener("visibilitychange", () => { if (state.engagementOpenedAt !== null) state.engagementFocusChanges += 1; });
function stopEngagementCamera() {
  if (state.engagementStream) state.engagementStream.getTracks().forEach((track) => track.stop());
  state.engagementStream = null;
}
$$("[data-close-dialog]").forEach((button) => {
  button.onclick = () => { stopEngagementCamera(); button.closest("dialog").close(); };
});

async function engagementFrames() {
  if (!$("#includeSnapshot").checked) return null;
  state.engagementStream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 }, audio: false });
  const video = $("#engagementVideo");
  video.srcObject = state.engagementStream;
  await new Promise((resolve) => { video.onloadeddata = resolve; });
  const canvas = $("#engagementCanvas");
  const context = canvas.getContext("2d");
  const frames = [];
  for (let index = 0; index < 8; index += 1) {
    context.drawImage(video, 0, 0, 320, 240);
    frames.push(canvas.toDataURL("image/jpeg", 0.72));
    if (index < 7) await new Promise((resolve) => setTimeout(resolve, 110));
  }
  stopEngagementCamera();
  return frames;
}

$("#toolForm").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("#runToolBtn");
  button.disabled = true;
  const phaseOne = ["quiz-generator", "automated-grader", "slide-summarizer"].includes(state.activeTool.slug);
  const originality = state.activeTool.slug === "plagiarism-detector";
  button.textContent = phaseOne ? "Generating output…" : originality ? "Checking submission…" : "Running module…";
  try {
    const input = $("#toolInput").value;
    const courseId = Number($("#toolCourse").value);
    const payload = {
      topic: input,
      question: input,
      text: input,
      ...(originality ? { submission_name: "Pasted submission", include_ai_likelihood: true } : {}),
      ...(state.activeTool.slug === "quiz-generator" ? quizOptionsFromInput(input) : {}),
    };
    if (state.activeTool.slug === "engagement-detector") {
      payload.signals = { active_seconds: Math.max(1, (performance.now() - state.engagementOpenedAt) / 1000), idle_seconds: 0, focus_changes: state.engagementFocusChanges };
      try { payload.image_frames_base64 = await engagementFrames(); } catch { toast("Camera unavailable; using consented behavioral signals only"); }
    }
    const files = [...$("#toolFiles").files];
    let data;
    if (files.length) {
      const form = new FormData();
      form.append("course_id", String(courseId));
      form.append("input", JSON.stringify(payload));
      files.forEach((file) => form.append("files", file));
      const response = await aiFetch(`/api/tools/${state.activeTool.slug}/run-with-attachments`, { method: "POST", headers: authHeaders(), body: form });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || "Document-backed module request failed");
      }
      data = await response.json();
    } else {
      data = await api(`/api/tools/${state.activeTool.slug}/run`, { method: "POST", body: JSON.stringify({ course_id: courseId, input: payload }) });
    }
    const visualNotes = (data.attachments || []).filter((item) => item.visual_status && item.visual_status !== "not_needed").map((item) => `<p class="${item.visual_status === "complete" ? "result-note" : "result-warning"}">${escapeHtml(item.name)}: ${escapeHtml(item.visual_detail || item.visual_status)}</p>`).join("");
    $("#toolResult").innerHTML = visualNotes + renderToolResult(state.activeTool.slug, data.result, data.source);
    $("#toolResult").classList.remove("hidden");
    $("#toolResult").scrollIntoView({ block: "nearest" });
    toast(`${state.activeTool.name} contract completed in ${data.source} mode`);
    await loadOverview();
  } catch (error) { toast(error.message, true); } finally { stopEngagementCamera(); button.disabled = false; button.innerHTML = phaseOne ? 'Generate output <span>✦</span>' : originality ? 'Check originality <span>✦</span>' : 'Run module <span>✦</span>'; }
};
$("#toolFiles").onchange = renderToolAttachments;

$("#addActivityBtn").onclick = () => {
  $("#activityForm").reset();
  $("#activityPublished").checked = true;
  $("#activityDialog").showModal();
};
$("#courseworkCourse").onchange = loadActivities;
$("#activityForm").onsubmit = async (event) => {
  event.preventDefault();
  const dueAt = new Date($("#activityDueAt").value);
  if (Number.isNaN(dueAt.getTime())) return toast("Choose a valid deadline", true);
  const points = $("#activityPoints").value;
  try {
    await api("/api/activities", { method: "POST", body: JSON.stringify({
      course_id: Number($("#activityCourse").value),
      kind: $("#activityKind").value,
      title: $("#activityTitle").value,
      description: $("#activityDescription").value,
      due_at: dueAt.toISOString(),
      max_points: points === "" ? null : Number(points),
      is_published: $("#activityPublished").checked,
    }) });
    $("#activityDialog").close();
    toast($("#activityPublished").checked ? "Coursework published" : "Coursework saved as draft");
    await loadActivities();
  } catch (error) { toast(error.message, true); }
};

$("#addUserBtn").onclick = () => $("#userDialog").showModal();
$("#assignAdvisorBtn").onclick = async () => {
  await loadPeople();
  const advisors = state.people.filter((person) => person.role === "advisor" && person.is_active);
  if (!advisors.length) toast("No advisor exists yet. Create a person with the Academic advisor role.", true);
  $("#advisorDialog").showModal();
};
$("#advisorForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/advisors/assignments", { method: "POST", body: JSON.stringify({ advisor_id: Number($("#advisorSelect").value), student_id: Number($("#advisorStudentSelect").value) }) });
    $("#advisorDialog").close();
    toast("Academic advisor assigned");
  } catch (error) { toast(error.message, true); }
};
$("#riskForm").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("#runRiskBtn");
  button.disabled = true;
  button.textContent = "Calculating…";
  const numeric = (selector) => $(selector).value === "" ? null : Number($(selector).value);
  const features = {
    previous_qualification_grade: numeric("#riskPreviousGrade"), admission_grade: numeric("#riskAdmissionGrade"),
    debtor: numeric("#riskDebtor"), tuition_fees_up_to_date: numeric("#riskTuition"), scholarship_holder: numeric("#riskScholarship"), daytime_attendance: numeric("#riskDaytime"),
    units_credited: numeric("#riskUnitsCredited"), units_enrolled: numeric("#riskUnitsEnrolled"), units_evaluated: numeric("#riskUnitsEvaluated"), units_approved: numeric("#riskUnitsApproved"), average_grade: numeric("#riskAverageGrade"), units_without_evaluations: numeric("#riskUnitsWithoutEvaluation"),
  };
  try {
    const result = await api(`/api/advisors/students/${state.activeRiskStudent}/risk-assessments`, { method: "POST", body: JSON.stringify({ features }) });
    const factors = result.top_factors.map((factor) => `<li><strong>${escapeHtml(factor.label)}</strong> — ${escapeHtml(factor.explanation)}</li>`).join("");
    $("#riskResult").innerHTML = `<div class="result-heading"><div><span>Student support risk estimate</span><small>${escapeHtml(result.model_version)}</small></div><strong class="result-status result-status-review">Advisor review</strong></div><div class="result-content"><div class="grade-score"><strong>${Math.round(result.risk_probability * 100)}%</strong><span>estimated risk · ${escapeHtml(label(result.risk_level))}</span></div><p class="review-notice">This is a screening estimate, not a prediction of an individual outcome. Check the input data and discuss support with the student.</p><p>${result.warning_triggered ? "The warning threshold was reached. Review the factors and consider supportive outreach." : "The warning threshold was not reached. Continue normal monitoring."}</p>${factors ? `<details class="result-expand"><summary>Contributing factors (${result.top_factors.length})</summary><ol>${factors}</ol></details>` : ""}</div>`;
    $("#riskResult").classList.remove("hidden");
    toast("Risk assessment saved for advisor review");
    await loadAnalytics();
  } catch (error) { toast(error.message, true); } finally { button.disabled = false; button.innerHTML = 'Calculate risk <span>✦</span>'; }
};
$("#userForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/users", { method: "POST", body: JSON.stringify({ full_name: $("#newName").value, email: $("#newEmail").value, username: $("#newUsername").value.trim() || null, password: $("#newPassword").value, role: $("#newRole").value }) });
    $("#userDialog").close();
    event.target.reset();
    toast("Account created");
    await Promise.all([loadPeople(), loadOverview()]);
  } catch (error) { toast(error.message, true); }
};

$("#addCourseBtn").onclick = async () => {
  try {
    const teachers = await api("/api/users?role=teacher");
    $("#courseTeacher").innerHTML = teachers.filter((person) => person.is_active).map((person) => `<option value="${person.id}">${escapeHtml(person.full_name)} · ${escapeHtml(person.email)}</option>`).join("");
    if (!$("#courseTeacher").options.length) return toast("Create an active lecturer account first", true);
    $("#courseDialog").showModal();
  } catch (error) { toast(error.message, true); }
};
$("#courseForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/courses", { method: "POST", body: JSON.stringify({ code: $("#courseCode").value, title: $("#courseTitle").value, description: $("#courseDescription").value, teacher_id: Number($("#courseTeacher").value) }) });
    $("#courseDialog").close();
    event.target.reset();
    toast("Unit created");
    await Promise.all([loadCourses(), loadOverview()]);
    await loadMaterials();
  } catch (error) { toast(error.message, true); }
};

$("#materialCourse").onchange = loadMaterials;
$("#searchKnowledgeBtn").onclick = () => searchKnowledge().catch((error) => toast(error.message, true));
$("#knowledgeQuery").onkeydown = (event) => { if (event.key === "Enter") { event.preventDefault(); searchKnowledge().catch((error) => toast(error.message, true)); } };
$("#uploadMaterialBtn").onclick = async () => { try { await uploadMaterial(); } catch (error) { toast(error.message, true); } };
$("#manageEnrollmentBtn").onclick = async () => { await loadEnrollments(); $("#enrollmentDialog").showModal(); };
$("#courseDetailResourcesBtn").onclick = async () => { $("#materialCourse").value = String(state.selectedCourseId); await navigate("materials"); };
$("#courseDetailActivityBtn").onclick = async () => { $("#courseworkCourse").value = String(state.selectedCourseId); await navigate("coursework"); };
$("#courseDetailEnrollBtn").onclick = async () => { $("#enrollmentCourse").value = String(state.selectedCourseId); await loadEnrollments(); $("#enrollmentDialog").showModal(); };
$("#enrollmentCourse").onchange = loadEnrollments;
$("#enrollmentForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    const courseId = $("#enrollmentCourse").value;
    const email = $("#enrollmentStudentEmail").value.trim();
    const candidate = await api(`/api/courses/${courseId}/enrollment-candidate?email=${encodeURIComponent(email)}`);
    $("#enrollmentCandidate").textContent = `${candidate.full_name} · ${candidate.email}`;
    if (candidate.is_enrolled) return toast("This student is already enrolled in the unit", true);
    await api(`/api/courses/${courseId}/students`, { method: "POST", body: JSON.stringify({ student_id: candidate.id }) });
    $("#enrollmentStudentEmail").value = "";
    $("#enrollmentCandidate").textContent = "";
    toast("Student enrolled");
    await Promise.all([loadEnrollments(), loadCourses(), loadOverview()]);
  } catch (error) { toast(error.message, true); }
};

$("#consentToggle").onchange = async (event) => {
  try {
    await api(`/api/dashboard/engagement-consent?enabled=${event.target.checked}`, { method: "PUT" });
    toast(event.target.checked ? "Engagement consent enabled" : "Engagement consent withdrawn");
  } catch (error) { event.target.checked = !event.target.checked; toast(error.message, true); }
};

function updateLLMOptions() {
  const ollama = $("#llmProvider").value === "ollama";
  const gemini = $("#llmProvider").value === "gemini";
  const locked = llmSettingsLocked && !geminiCanManage;
  $("#configureGeminiBtn").classList.toggle("hidden", !geminiCanManage);
  $("#llmOwnerHint").textContent = geminiCanManage
    ? "You are the private owner. Choose a local model or Configure Gemini API. Switching to local pauses Gemini for all accounts; your API key is kept encrypted. Your local text model applies to your tools, and lecture images use the local vision model. Saving Gemini re-enables text and vision for all accounts."
    : "Gemini API keys are managed by the private owner account, not the demo Admin. Sign out and sign in with your private owner login to configure Gemini. Local presets remain fixed for this account.";
  $("#geminiOptions").classList.toggle("hidden", !gemini);
  $("#geminiAdminOptions").classList.toggle("hidden", !geminiCanManage);
  $("#ollamaOptions").classList.toggle("hidden", !ollama);
  $("#qwenModelHint").classList.toggle("hidden", ollama || gemini);
  $("#llmProvider").disabled = !geminiCanManage && (geminiEnabled || locked);
  $("#llmModel").disabled = !ollama || locked;
  $("#llmModel").required = ollama && !locked;
  $("#refreshLLMModels").disabled = locked;
  $("#saveLLMSettings").disabled = gemini ? !geminiCanManage : locked;
  $("#saveLLMSettings").textContent = gemini ? "Save Gemini for all accounts" : geminiCanManage && geminiEnabled ? "Use local model (pause Gemini)" : "Apply to all my LLM tools";
}

async function refreshLLMModels(selected = "") {
  const button = $("#refreshLLMModels");
  button.disabled = true;
  $("#llmSettingsStatus").textContent = "Connecting to Ollama...";
  try {
    const { models } = await api("/api/llm/models");
    $("#llmModel").innerHTML = models.map((model) => `<option value="${escapeHtml(model)}">${escapeHtml(model)}</option>`).join("");
    if (models.includes(selected)) $("#llmModel").value = selected;
    $("#llmSettingsStatus").textContent = models.length ? "" : "No models found. Download a text/chat model in Ollama, then refresh.";
  } catch (error) {
    $("#llmModel").innerHTML = "";
    $("#llmSettingsStatus").textContent = error.message;
  } finally { button.disabled = llmSettingsLocked && !geminiCanManage; }
}

$("#llmSettingsBtn").onclick = async () => {
  $("#llmSettingsStatus").textContent = "";
  $("#llmSettingsDialog").showModal();
  try {
    const [settings, cloud] = await Promise.all([api("/api/llm/settings"), api("/api/llm/cloud-settings")]);
    geminiCanManage = cloud.can_manage;
    geminiEnabled = cloud.enabled;
    $("#geminiTextModel").value = cloud.text_model;
    $("#geminiVisionModel").value = cloud.vision_model;
    $("#geminiApiKey").value = "";
    $("#geminiKeyStatus").textContent = cloud.key_configured ? "A server-side Gemini key is configured." : "No Gemini key is configured yet. The private administrator can add one here.";
    llmSettingsLocked = Boolean(settings.locked);
    $("#llmProvider").value = settings.provider;
    updateLLMOptions();
    if (settings.provider === "ollama") await refreshLLMModels(settings.model);
    if (llmSettingsLocked && !geminiCanManage && settings.provider === "ollama") {
      if (![...$("#llmModel").options].some((option) => option.value === settings.model)) {
        $("#llmModel").add(new Option(settings.model, settings.model));
      }
      $("#llmModel").value = settings.model;
      const connectionMessage = $("#llmSettingsStatus").textContent;
      $("#llmSettingsStatus").textContent = `Fixed local model: ${settings.model}. ${connectionMessage}`.trim();
    }
  } catch (error) { $("#llmSettingsStatus").textContent = error.message; }
};
$("#llmProvider").onchange = async () => {
  $("#llmSettingsStatus").textContent = "";
  updateLLMOptions();
  if ($("#llmProvider").value === "ollama") await refreshLLMModels();
};
$("#configureGeminiBtn").onclick = () => {
  if (!geminiCanManage) return;
  $("#llmProvider").value = "gemini";
  $("#llmSettingsStatus").textContent = "";
  updateLLMOptions();
};
$("#llmSettingsDialog").addEventListener("close", () => { $("#geminiApiKey").value = ""; });
$("#refreshLLMModels").onclick = () => refreshLLMModels($("#llmModel").value);
$("#testGeminiSettings").onclick = async () => {
  const button = $("#testGeminiSettings");
  button.disabled = true;
  try { const result = await api("/api/llm/cloud-settings/test", {method: "POST"}); $("#llmSettingsStatus").textContent = result.notice; }
  catch (error) { $("#llmSettingsStatus").textContent = error.message; }
  finally { button.disabled = !geminiCanManage; }
};
$("#llmSettingsForm").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("#saveLLMSettings");
  button.disabled = true;
  try {
    if ($("#llmProvider").value === "gemini") {
      const input = {text_model: $("#geminiTextModel").value.trim(), vision_model: $("#geminiVisionModel").value.trim()};
      if ($("#geminiApiKey").value.trim()) input.api_key = $("#geminiApiKey").value.trim();
      try { const cloud = await api("/api/llm/cloud-settings", {method: "PUT", body: JSON.stringify(input)}); geminiEnabled = cloud.enabled; }
      finally { $("#geminiApiKey").value = ""; }
      $("#llmSettingsDialog").close();
      toast("Gemini now powers text and vision for all accounts");
      return;
    }
    const selection = { provider: $("#llmProvider").value, model: $("#llmProvider").value === "ollama" ? $("#llmModel").value : "" };
    if (selection.provider === "ollama" && !selection.model) throw new Error("Choose an installed Ollama model first.");
    const saved = await api("/api/llm/settings", { method: "PUT", body: JSON.stringify(selection) });
    llmSettingsLocked = Boolean(saved.locked);
    if (geminiCanManage) geminiEnabled = false;
    $("#llmSettingsDialog").close();
    toast(`Using ${selection.provider === "ollama" ? selection.model : "Qwen"} for all your LLM tools${geminiCanManage ? "; Gemini paused and saved key retained" : ""}`);
  } catch (error) { $("#llmSettingsStatus").textContent = error.message; }
  finally { updateLLMOptions(); }
};

async function pollStartup() {
  try {
    const response = await fetch("/api/startup");
    if (!response.ok) throw new Error("Startup status unavailable");
    const status = await response.json();
    const banner = $("#startupBanner");
    banner.classList.toggle("hidden", !status.loading && !status.error);
    banner.textContent = status.loading
      ? `${status.stage || "Preparing AI tools"}... Courses and materials are available.`
      : (status.error || "");
    if (status.loading) setTimeout(pollStartup, 2000);
  } catch { setTimeout(pollStartup, 5000); }
}
let backendCheckTimer, backendCheckRunning = false;
function markBackendOffline() {
  state.backendAvailable = false;
  const status = $("#backendAvailability");
  status.dataset.state = "offline";
  status.innerHTML = 'Backend unavailable. Check the server or website launcher, then try again. <button type="button" class="text-button" data-retry-backend>Check again</button>';
  $("#assistantSend").disabled = true;
  $("#loginForm button[type=submit]").disabled = true;
}

async function checkBackendAvailability() {
  if (backendCheckRunning) return;
  clearTimeout(backendCheckTimer);
  backendCheckRunning = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch("/api/health", {cache: "no-store", signal: controller.signal});
    const health = response.ok ? await response.json() : {};
    if (health.app !== "IALP" || health.database !== "healthy") throw new Error("Not available");
    state.backendAvailable = true;
    $("#backendAvailability").dataset.state = "online";
    $("#backendAvailability").textContent = "Backend connected · Your courses, chats and files are available";
    $("#loginForm button[type=submit]").disabled = false;
    $("#assistantSend").disabled = state.assistantBusy || !state.courses.length || state.user?.role === "advisor";
    if (state.connectionRecovery && state.token && !state.user) {
      state.connectionRecovery = false;
      try { await enterApp(); } catch { state.connectionRecovery = Boolean(state.token); }
    }
  } catch { markBackendOffline(); }
  finally { clearTimeout(timeout); backendCheckRunning = false; backendCheckTimer = setTimeout(checkBackendAvailability, 20000); }
}
pollStartup();
checkBackendAvailability();
(async () => { if (state.token) { try { await enterApp(); } catch { state.connectionRecovery = Boolean(state.token); checkBackendAvailability(); } } })();
