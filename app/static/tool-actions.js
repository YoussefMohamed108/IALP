/* The assistant's extra tools, each as one plain-language tab next to the chat:
 * a short explanation, only the fields that tool needs, one button, and the
 * result shown right underneath. Tools that need no input run in one click.
 * Loads after app.js (uses state, api, aiFetch, authHeaders, toast, $, $$).
 */
const TOOL_ACTIONS = {
  // Students
  "path-recommender": {
    tab: "Study next",
    title: "What should I study next?",
    blurb: "Get the topics to focus on next, based on how you did in practice questions.",
    button: "Suggest topics",
    fields: [],
    payload: () => ({}),
  },
  "adaptive-difficulty": {
    tab: "My progress",
    title: "How am I doing?",
    blurb: "How well you know each topic in this course. It updates every time you answer a practice question in the chat.",
    button: "Refresh",
    fields: [],
    local: true,  // Reads saved progress; no AI request.
  },
  "engagement-detector": {
    tab: "Focus check",
    title: "How focused is this study session?",
    blurb: "A quick, private reflection on your focus. It is never used for grades. You can include a 9-second camera sample if you allowed it in Privacy; images are not kept.",
    button: "Check my focus",
    fields: [{ name: "reflection", label: "How is your session going? (optional)", type: "textarea", placeholder: "e.g. I keep getting distracted by my phone" }],
    camera: true,
    payload: (values) => ({ text: values.reflection, signals: {
      active_seconds: Math.max(1, (performance.now() - (state.engagementOpenedAt ?? performance.now())) / 1000),
      idle_seconds: 0, focus_changes: state.engagementFocusChanges } }),
  },
  // Lecturers
  "automated-grader": {
    tab: "Mark an answer",
    title: "Suggest a mark for a student's answer",
    blurb: "Paste the answer and what a good answer contains. You get a suggested mark with feedback to check before you give a grade.",
    button: "Suggest a mark",
    fields: [
      { name: "answer", label: "Student's answer", type: "textarea", required: true, placeholder: "Paste the student's answer" },
      { name: "reference", label: "Model answer or marking notes", type: "textarea", placeholder: "What a full-mark answer should include" },
      { name: "max", label: "Out of", type: "number", value: "10", min: "1", max: "1000" },
      { name: "files", label: "Or attach a rubric or model answer", type: "file", accept: ".pdf,.pptx,.docx" },
    ],
    validate: (values, files) => (!values.reference.trim() && !files.length) ? "Add a model answer, marking notes or a rubric file so the mark has something to compare against." : "",
    payload: (values) => ({ text: values.answer, submission: values.answer, reference_answer: values.reference, max_score: Number(values.max) || 10 }),
  },
  "plagiarism-detector": {
    tab: "Check originality",
    title: "Check a submission for copied text",
    blurb: "Paste a submission or attach it. It is compared with this unit's lecture files and any extra sources you attach, and checked for AI-like writing.",
    button: "Check originality",
    fields: [
      { name: "text", label: "Submission text", type: "textarea", placeholder: "Paste the submission, or leave this empty and attach it as the first file" },
      { name: "files", label: "Files (the first is the submission if the box above is empty; others are extra sources)", type: "file", accept: ".pdf,.pptx,.docx" },
    ],
    validate: (values, files) => (!values.text.trim() && !files.length) ? "Paste the submission or attach it as a file." : "",
    payload: (values) => ({ text: values.text, submission_name: "Pasted submission", include_ai_likelihood: true }),
  },
};

let activeAssistantTab = "chat";

function renderToolTabs() {
  const tools = state.tools.filter((tool) => TOOL_ACTIONS[tool.slug]);
  $("#assistantTabs").innerHTML = ['<button type="button" role="tab" class="tab" data-assistant-tab="chat">Chat</button>',
    ...tools.map((tool) => `<button type="button" role="tab" class="tab" data-assistant-tab="${tool.slug}">${escapeHtml(TOOL_ACTIONS[tool.slug].tab)}</button>`)].join("");
  $("#assistantTabs").classList.toggle("hidden", !tools.length);
  $("#toolPanels").innerHTML = tools.map((tool) => toolPanelHtml(tool.slug)).join("");
  $$("[data-assistant-tab]").forEach((button) => { button.onclick = () => showAssistantTab(button.dataset.assistantTab); });
  $$("[data-tool-form]").forEach((form) => { form.onsubmit = (event) => { event.preventDefault(); runToolAction(form.dataset.toolForm); }; });
  $$('[data-tool-form] input[type="file"]').forEach((input) => { input.onchange = () => renderToolFiles(input); });
  const consent = $("#focusConsentBtn");
  if (consent) consent.onclick = enableFocusConsent;
  showAssistantTab(tools.some((tool) => tool.slug === activeAssistantTab) ? activeAssistantTab : "chat");
}

function toolPanelHtml(slug) {
  const action = TOOL_ACTIONS[slug];
  const field = (item) => {
    const id = `tool-${slug}-${item.name}`;
    if (item.type === "textarea") return `<label for="${id}">${escapeHtml(item.label)}<textarea id="${id}" name="${item.name}" rows="5" maxlength="100000" ${item.required ? "required" : ""} placeholder="${escapeHtml(item.placeholder || "")}"></textarea></label>`;
    if (item.type === "file") return `<label class="file-field" for="${id}">${escapeHtml(item.label)}<input id="${id}" name="${item.name}" type="file" multiple accept="${item.accept}"><span class="tool-file-list muted"></span></label>`;
    return `<label class="short-field" for="${id}">${escapeHtml(item.label)}<input id="${id}" name="${item.name}" type="${item.type}" value="${escapeHtml(item.value || "")}" min="${item.min || ""}" max="${item.max || ""}"></label>`;
  };
  const camera = action.camera ? `<div class="focus-camera"><label class="check-row"><input id="includeSnapshot" type="checkbox"><span>Include a 9-second camera sample</span></label><p class="form-hint" id="focusConsentNote">Camera samples need your permission first. <button type="button" class="text-button compact" id="focusConsentBtn">Allow in Privacy</button></p><p id="engagementCaptureStatus" class="form-hint" role="status" aria-live="polite"></p><video id="engagementVideo" class="hidden" autoplay muted playsinline></video><canvas id="engagementCanvas" class="hidden" width="320" height="240"></canvas></div>` : "";
  return `<section id="tool-panel-${slug}" class="panel tool-panel hidden" role="tabpanel" aria-label="${escapeHtml(action.tab)}">
    <div class="tool-panel-head"><h2>${escapeHtml(action.title)}</h2><p class="muted">${escapeHtml(action.blurb)}</p></div>
    <form class="tool-panel-form${action.fields.length ? "" : " tool-panel-oneclick"}" data-tool-form="${slug}">${action.fields.map(field).join("")}${camera}
      <p class="form-error" data-tool-error></p>
      <div class="button-row"><button class="primary" type="submit" data-tool-run>${escapeHtml(action.button)}</button><span class="muted tool-course-note">For <strong data-tool-course></strong></span></div>
    </form>
    <div class="tool-panel-result" data-tool-result aria-live="polite"></div>
  </section>`;
}

function renderToolFiles(input) {
  const files = [...input.files];
  input.parentElement.querySelector(".tool-file-list").textContent = files.length ? files.map((file) => `${file.name} (${formatBytes(file.size)})`).join(", ") : "";
}

function selectedCourseLabel() {
  const select = $("#assistantCourse");
  return select.selectedOptions[0]?.textContent || "no course selected";
}

function showAssistantTab(tab) {
  activeAssistantTab = tab;
  $$("[data-assistant-tab]").forEach((button) => {
    const active = button.dataset.assistantTab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  $("#assistantChatPanel").classList.toggle("hidden", tab !== "chat");
  $$(".tool-panel").forEach((panel) => panel.classList.toggle("hidden", panel.id !== `tool-panel-${tab}`));
  $$("[data-tool-course]").forEach((element) => { element.textContent = selectedCourseLabel(); });
  if (tab === "engagement-detector") {
    state.engagementOpenedAt = performance.now();
    state.engagementFocusChanges = 0;
    refreshFocusConsent().catch(() => {});
  } else {
    state.engagementOpenedAt = null;
    stopEngagementCamera();
  }
  // Tools without inputs answer straight away.
  const panel = $(`#tool-panel-${tab}`);
  if (panel && !TOOL_ACTIONS[tab].fields.length && !panel.querySelector("[data-tool-result]").innerHTML) runToolAction(tab);
}

async function openToolTab(slug) {
  await navigate("tools");
  if ($(`#tool-panel-${slug}`)) showAssistantTab(slug);
}

/* Send a ready-made prompt to the chat (used by results' follow-up buttons). */
async function askInChat(prompt) {
  if (state.assistantBusy) return toast("The assistant is still working on your last request.", true);
  await navigate("tools");
  showAssistantTab("chat");
  $("#assistantPrompt").value = prompt;
  $("#assistantForm").requestSubmit();
}

async function runToolAction(slug) {
  const action = TOOL_ACTIONS[slug];
  const panel = $(`#tool-panel-${slug}`);
  const form = panel.querySelector("[data-tool-form]");
  const button = panel.querySelector("[data-tool-run]");
  const result = panel.querySelector("[data-tool-result]");
  const error = panel.querySelector("[data-tool-error]");
  const courseId = Number($("#assistantCourse").value);
  error.textContent = "";
  if (!courseId) { error.textContent = "Choose a course first."; return; }
  const values = Object.fromEntries(action.fields.filter((item) => item.type !== "file").map((item) => [item.name, form.elements[item.name].value]));
  const files = action.fields.some((item) => item.type === "file") ? [...form.elements.files.files] : [];
  const problem = action.validate?.(values, files);
  if (problem) { error.textContent = problem; return; }
  button.disabled = true;
  const label = button.textContent;
  button.textContent = "Working…";
  result.innerHTML = action.local ? "" : '<p class="tool-working">Working on it. The AI runs on the project PC, so this can take up to a minute.</p>';
  try {
    if (action.local) { result.innerHTML = renderProgress(await loadStudentProgress(courseId)); bindFollowUps(result); return; }
    const payload = action.payload(values);
    if (action.camera) {
      const captured = await engagementFrames();
      if (captured) { payload.image_frames_base64 = captured.frames; payload.image_frame_timestamps_ms = captured.timestampsMs; }
    }
    let data;
    if (files.length) {
      const body = new FormData();
      body.append("course_id", String(courseId));
      body.append("input", JSON.stringify(payload));
      files.forEach((file) => body.append("files", file));
      const response = await aiFetch(`/api/tools/${slug}/run-with-attachments`, { method: "POST", headers: authHeaders(), body });
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || "The request failed. Please try again.");
      data = await response.json();
    } else {
      data = await api(`/api/tools/${slug}/run`, { method: "POST", body: JSON.stringify({ course_id: courseId, input: payload }) });
    }
    const notes = (data.attachments || []).filter((item) => item.visual_status && item.visual_status !== "not_needed")
      .map((item) => `<p class="${item.visual_status === "complete" ? "result-note" : "result-warning"}">${escapeHtml(item.name)}: ${escapeHtml(item.visual_detail || item.visual_status)}</p>`).join("");
    result.innerHTML = slug === "path-recommender" ? renderStudyNext(data.result) : `<div class="assistant-result">${notes}${renderToolResult(slug, data.result, data.source)}</div>`;
    bindFollowUps(result);
    if (action.camera) $("#engagementCaptureStatus").textContent = "Done. Camera images were not kept.";
    loadOverview().catch(() => {});
  } catch (failure) {
    result.innerHTML = "";
    if (failure.name !== "AbortError") error.textContent = failure.message;
  } finally {
    if (action.camera) stopEngagementCamera();
    button.disabled = false;
    button.textContent = label;
  }
}

/* "Study next" in plain words: each topic with one-click practice or an explanation in the chat. */
function renderStudyNext(result) {
  const items = result.recommendations || [];
  if (!items.length) {
    return '<div class="progress-empty"><p>There is nothing to suggest yet. Answer a few practice questions first, then come back here.</p><button type="button" class="primary" data-ask="/quiz Make 5 MCQ questions to check my understanding of this course">Start a practice quiz</button></div>';
  }
  return `<ol class="study-next">${items.slice(0, 5).map((item) => {
    const percent = Math.round((item.current_mastery || 0) * 100);
    const minutes = item.estimated_minutes ? ` · about ${item.estimated_minutes} min` : "";
    const topic = escapeHtml(item.concept);
    return `<li class="follow-up-row"><div class="row-main"><strong>${topic}</strong><small>You know about ${percent}% of this${minutes}</small></div><div class="button-row"><button type="button" class="primary compact" data-ask="/quiz Make 5 MCQ questions about ${topic}">Practise</button><button type="button" class="secondary compact" data-ask="/tutor Explain ${topic} with an example">Explain it</button></div></li>`;
  }).join("")}</ol>`;
}

function bindFollowUps(root) {
  root.querySelectorAll("[data-ask]").forEach((button) => { button.onclick = () => askInChat(button.dataset.ask).catch((failure) => toast(failure.message, true)); });
}

async function loadStudentProgress(courseId) {
  const data = await api(`/api/analytics/student-model?course_id=${encodeURIComponent(courseId)}`);
  return [...data.concepts].sort((left, right) => left.mastery - right.mastery);
}

function renderProgress(concepts, limit = 50) {
  if (!concepts.length) {
    return '<div class="progress-empty"><p>No progress yet. Answer a few practice questions and your topics will show up here.</p><button type="button" class="primary" data-ask="/quiz Make 5 MCQ questions to check my understanding of this course">Start a practice quiz</button></div>';
  }
  return `<div class="list">${concepts.slice(0, limit).map((item) => {
    const percent = Math.round(item.mastery * 100);
    const level = percent >= 75 ? ["Strong", "risk-low"] : percent >= 45 ? ["Getting there", "risk-medium"] : ["Needs practice", "risk-high"];
    return `<div class="list-row"><div class="row-main"><strong>${escapeHtml(item.concept)}</strong><small>${item.attempts} question${item.attempts === 1 ? "" : "s"} answered</small></div><div class="meter wide-meter" aria-label="${percent}%"><span style="width:${percent}%"></span></div><span class="pill ${level[1]}">${level[0]}</span><button type="button" class="secondary compact" data-ask="/quiz Make 5 MCQ questions about ${escapeHtml(item.concept)}">Practise</button></div>`;
  }).join("")}</div>`;
}

async function loadDashboardProgress() {
  const target = $("#dashboardProgress");
  const courseId = Number($("#assistantCourse").value || state.courses[0]?.id);
  if (!target || !courseId) { if (target) target.innerHTML = '<p class="empty-state">Your topic progress appears once you are enrolled in a course.</p>'; return; }
  target.innerHTML = renderProgress(await loadStudentProgress(courseId), 4);
  bindFollowUps(target);
}

async function refreshFocusConsent() {
  const profile = await api("/api/dashboard/student-profile");
  const allowed = Boolean(profile.webcam_consent);
  $("#includeSnapshot").disabled = !allowed;
  if (!allowed) $("#includeSnapshot").checked = false;
  $("#focusConsentNote").classList.toggle("hidden", allowed);
}

async function enableFocusConsent() {
  await api("/api/dashboard/engagement-consent?enabled=true", { method: "PUT" });
  $("#consentToggle").checked = true;
  toast("Camera sample allowed. You can turn this off any time in Privacy.");
  await refreshFocusConsent();
}

document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-open-tool]");
  if (opener) openToolTab(opener.dataset.openTool).catch((failure) => toast(failure.message, true));
});
$("#assistantCourse").addEventListener("change", () => {
  $$("[data-tool-result]").forEach((element) => { element.innerHTML = ""; });
  $$("[data-tool-course]").forEach((element) => { element.textContent = selectedCourseLabel(); });
  const panel = $(`#tool-panel-${activeAssistantTab}`);
  if (panel && !TOOL_ACTIONS[activeAssistantTab].fields.length) runToolAction(activeAssistantTab);
});
