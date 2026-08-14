const state = {
  token: localStorage.getItem("ialp_token"),
  user: null,
  tools: [],
  courses: [],
  activities: [],
  people: [],
  activeTool: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const demo = {
  admin: ["admin@ialp.local", "Admin123!"],
  teacher: ["teacher@ialp.local", "Teacher123!"],
  student: ["student@ialp.local", "Student123!"],
};

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && path !== "/api/auth/login") {
    logout();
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
  $("#userRole").textContent = state.user.role;
  $("#userInitials").textContent = initials(state.user.full_name);
  const isManager = ["admin", "teacher"].includes(state.user.role);
  $$(".manager-only").forEach((element) => element.classList.toggle("hidden", !isManager));
  $$(".analytics-only").forEach((element) => element.classList.toggle("hidden", !["admin", "teacher", "advisor"].includes(state.user.role)));
  $$(".admin-only").forEach((element) => element.classList.toggle("hidden", state.user.role !== "admin"));
  $$(".student-only").forEach((element) => element.classList.toggle("hidden", state.user.role !== "student"));
  $("#newRole").innerHTML = state.user.role === "teacher"
    ? '<option value="student">Student</option>'
    : '<option value="student">Student</option><option value="teacher">Teacher</option><option value="advisor">Academic advisor</option><option value="admin">Admin</option>';
  await navigate("overview");
  await Promise.all([
    loadOverview(),
    loadTools(),
    loadCourses(),
    isManager ? loadPeople() : Promise.resolve(),
    state.user.role === "student" ? loadPrivacy() : Promise.resolve(),
  ]);
  await Promise.all([loadMaterials(), loadActivities()]);
}

async function loadOverview() {
  const data = await api("/api/dashboard");
  const copy = {
    admin: ["Good systems make good learning possible.", "Monitor access, courses, and every service behind the learning experience."],
    teacher: ["Teach the class. See the individual.", "Manage material, students, and live academic signals from one place."],
    student: ["Your next best step is ready.", "Learn, review course material, and control how your data is used."],
    advisor: ["Support the students assigned to you.", "Review privacy-scoped academic signals and coordinate timely intervention."],
  }[state.user.role];
  $("#welcomeHeading").textContent = copy[0];
  $("#welcomeCopy").textContent = copy[1];
  const labels = {
    admin: { users: "Total users", teachers: "Teachers", students: "Students", courses: "Active courses" },
    teacher: { courses: "My courses", students: "My students", ai_jobs: "AI jobs", tools: "Module contracts" },
    student: { courses: "My courses", knowledge: "Knowledge score", engagement: "Engagement", tools: "Available tools" },
    advisor: { assigned_students: "Assigned students", tools: "Support tools" },
  }[state.user.role];
  $("#metricGrid").innerHTML = Object.entries(data.metrics).map(([key, value]) => `<article class="metric-card"><span><i></i>${labels[key] || key}</span><strong>${escapeHtml(value)}${["knowledge", "engagement"].includes(key) ? "%" : ""}</strong></article>`).join("");
  $("#recentJobs").innerHTML = data.recent_jobs.length
    ? data.recent_jobs.map((job) => `<div class="activity-item"><span class="activity-symbol">AI</span><div><strong>${escapeHtml(label(job.module))}</strong><small>${job.latency_ms} ms · ${escapeHtml(job.status)}</small></div><time>${new Date(job.created_at).toLocaleDateString()}</time></div>`).join("")
    : '<div class="empty-state">Module activity will appear here after integration tests.</div>';
}

async function loadTools() {
  state.tools = await api("/api/tools");
  $("#toolGrid").innerHTML = state.tools.map((tool) => `<article class="tool-card"><span class="tool-icon">${escapeHtml(tool.icon)}</span><h4>${escapeHtml(tool.name)}</h4><p>${escapeHtml(tool.description)}</p><button data-tool="${tool.slug}">Open contract →</button></article>`).join("");
  $$('[data-tool]').forEach((button) => { button.onclick = () => openTool(button.dataset.tool); });
}

function openTool(slug) {
  state.activeTool = state.tools.find((tool) => tool.slug === slug);
  $("#toolDialogIcon").textContent = state.activeTool.icon;
  $("#toolDialogTitle").textContent = state.activeTool.name;
  $("#toolDialogDescription").textContent = `${state.activeTool.description} This currently uses the integration stub until the real module is connected.`;
  $("#toolInput").value = "";
  $("#toolFiles").value = "";
  renderToolAttachments();
  $("#toolResult").classList.add("hidden");
  $("#toolDialog").showModal();
}

function renderToolAttachments() {
  const files = [...$("#toolFiles").files];
  $("#toolAttachmentList").innerHTML = files.length
    ? files.map((file) => `<span class="attachment-chip"><strong>${escapeHtml(file.name)}</strong><small>${formatBytes(file.size)}</small></span>`).join("")
    : '<span class="muted">No supporting documents selected.</span>';
}

async function loadCourses() {
  state.courses = await api("/api/courses");
  $("#courseGrid").innerHTML = state.courses.length
    ? state.courses.map((course) => `<article class="course-card"><span class="course-code">${escapeHtml(course.code)}</span><h4>${escapeHtml(course.title)}</h4><p>${escapeHtml(course.description || "Course knowledge workspace")}</p><div class="course-meta"><span>${escapeHtml(course.teacher_name)}</span><strong>${course.student_count} student${course.student_count === 1 ? "" : "s"}</strong></div></article>`).join("")
    : '<div class="empty-state">No courses are available yet.</div>';
  const options = state.courses.map((course) => `<option value="${course.id}">${escapeHtml(course.code)} · ${escapeHtml(course.title)}</option>`).join("");
  $("#materialCourse").innerHTML = options;
  $("#enrollmentCourse").innerHTML = options;
  $("#toolCourse").innerHTML = options;
  $("#activityCourse").innerHTML = options;
  $("#courseworkCourse").innerHTML = `<option value="">All courses</option>${options}`;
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

async function loadActivities() {
  const selectedCourse = $("#courseworkCourse").value;
  const suffix = selectedCourse ? `?course_id=${encodeURIComponent(selectedCourse)}` : "";
  state.activities = await api(`/api/activities${suffix}`);
  const published = state.activities.filter((item) => item.is_published);
  $("#upcomingActivities").innerHTML = published.length
    ? published.slice(0, 4).map((item) => `<div class="deadline-row"><span class="deadline-date"><strong>${new Date(item.due_at).getDate()}</strong><small>${new Date(item.due_at).toLocaleDateString([], { month: "short" })}</small></span><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.course_code)} · ${escapeHtml(activityStatusLabel(item.status))}</small></div><span class="activity-type">${escapeHtml(item.kind)}</span></div>`).join("")
    : '<div class="empty-state">No published deadlines yet.</div>';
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
  state.people = await api("/api/users");
  $("#peopleTable").innerHTML = state.people.map((person) => `<tr><td><div class="person-cell"><span class="avatar">${escapeHtml(initials(person.full_name))}</span><div><strong>${escapeHtml(person.full_name)}</strong><br><small class="muted">${escapeHtml(person.email)}</small></div></div></td><td><span class="role-pill">${escapeHtml(person.role)}</span></td><td class="${person.is_active ? "status-active" : "muted"}">${person.is_active ? "● Active" : "○ Disabled"}</td><td>${person.role === "admin" ? "All areas" : person.role === "teacher" ? "Courses + students" : "Enrolled courses"}</td></tr>`).join("");
  const students = state.people.filter((person) => person.role === "student" && person.is_active);
  $("#enrollmentStudent").innerHTML = students.map((student) => `<option value="${student.id}">${escapeHtml(student.full_name)} · ${escapeHtml(student.email)}</option>`).join("");
  $("#advisorStudentSelect").innerHTML = students.map((student) => `<option value="${student.id}">${escapeHtml(student.full_name)} · ${escapeHtml(student.email)}</option>`).join("");
  const advisors = state.people.filter((person) => person.role === "advisor" && person.is_active);
  $("#advisorSelect").innerHTML = advisors.map((advisor) => `<option value="${advisor.id}">${escapeHtml(advisor.full_name)} · ${escapeHtml(advisor.email)}</option>`).join("");
}

async function loadMaterials() {
  const courseId = $("#materialCourse").value;
  if (!courseId) {
    $("#materialList").innerHTML = '<div class="empty-state">No course selected.</div>';
    return;
  }
  const materials = await api(`/api/courses/${courseId}/materials`);
  $("#materialList").innerHTML = materials.length
    ? materials.map((material) => `<div class="material-row"><span class="material-icon">${escapeHtml(material.name.split(".").pop().toUpperCase())}</span><div><strong>${escapeHtml(material.name)}</strong><small>${formatBytes(material.size_bytes)} · ${escapeHtml(label(material.status))} · ${material.chunk_count} searchable chunk${material.chunk_count === 1 ? "" : "s"}</small></div><div class="row-actions"><button class="secondary compact" data-download="${material.id}">Download</button>${["admin", "teacher"].includes(state.user.role) ? `<button class="danger-link" data-archive="${material.id}">Archive</button>` : ""}</div></div>`).join("")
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
  if (!courseId) return;
  const students = await api(`/api/courses/${courseId}/students`);
  $("#enrollmentList").innerHTML = students.length
    ? students.map((student) => `<div class="activity-item"><span class="avatar">${escapeHtml(initials(student.full_name))}</span><div><strong>${escapeHtml(student.full_name)}</strong><small>${escapeHtml(student.email)}</small></div><button class="danger-link" data-remove-student="${student.id}">Remove</button></div>`).join("")
    : '<div class="empty-state">No students enrolled in this course.</div>';
  $$('[data-remove-student]').forEach((button) => { button.onclick = async () => { await api(`/api/courses/${courseId}/students/${button.dataset.removeStudent}`, { method: "DELETE" }); toast("Student removed"); await Promise.all([loadEnrollments(), loadCourses(), loadOverview()]); }; });
}

async function loadAnalytics() {
  if (state.user.role === "student") return;
  const data = await api("/api/analytics/students");
  const averageRisk = data.summary.average_risk === null ? "Restricted" : `${Math.round(data.summary.average_risk * 100)}%`;
  $("#analyticsSummary").innerHTML = `<article class="metric-card"><span><i></i>Students</span><strong>${data.summary.total}</strong></article><article class="metric-card"><span><i></i>High risk</span><strong>${state.user.role === "advisor" ? data.summary.high_risk : "Restricted"}</strong></article><article class="metric-card"><span><i></i>Average risk</span><strong>${averageRisk}</strong></article>`;
  $("#analyticsTable").innerHTML = data.students.map((student) => `<tr><td><strong>${escapeHtml(student.name)}</strong><br><small class="muted">${escapeHtml(student.email)}</small></td><td><span class="role-pill risk-${student.risk_level}">${escapeHtml(student.risk_level)}</span></td><td>${Math.round(student.engagement * 100)}%</td><td>${escapeHtml(Object.keys(student.knowledge_state).length ? JSON.stringify(student.knowledge_state) : "Awaiting module data")}</td></tr>`).join("");
}

async function loadAudit() {
  if (state.user.role !== "admin") return;
  const data = await api("/api/audit-logs?limit=100");
  $("#auditTable").innerHTML = data.items.map((item) => `<tr><td>${new Date(item.created_at).toLocaleString()}</td><td><strong>${escapeHtml(item.action)}</strong></td><td>${item.actor_id ?? "System"}</td><td>${escapeHtml(item.target_type)} ${escapeHtml(item.target_id || "")}</td></tr>`).join("");
}

async function loadPrivacy() {
  if (state.user.role !== "student") return;
  const profile = await api("/api/dashboard/student-profile");
  $("#consentToggle").checked = Boolean(profile.webcam_consent);
}

async function navigate(page) {
  const pageTitles = {
    overview: "Overview",
    tools: "AI learning tools",
    courses: "Courses",
    coursework: "Coursework",
    materials: "Lecture materials",
    people: "People",
    analytics: "Analytics",
    audit: "Audit log",
    privacy: "Privacy",
  };
  $$(".page").forEach((element) => element.classList.remove("active"));
  $(`#${page}Page`).classList.add("active");
  $$(".nav-item[data-page]").forEach((element) => element.classList.toggle("active", element.dataset.page === page));
  $("#pageTitle").textContent = pageTitles[page] || page;
  $(".sidebar").classList.remove("open");
  if (page === "materials") await loadMaterials();
  if (page === "coursework") await loadActivities();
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
$("#menuBtn").onclick = () => $(".sidebar").classList.toggle("open");
$$("[data-close-dialog]").forEach((button) => {
  button.onclick = () => button.closest("dialog").close();
});

$("#toolForm").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("#runToolBtn");
  button.disabled = true;
  button.textContent = "Running integration stub…";
  try {
    const input = $("#toolInput").value;
    const courseId = Number($("#toolCourse").value);
    const payload = { topic: input, question: input, text: input };
    const files = [...$("#toolFiles").files];
    let data;
    if (files.length) {
      const form = new FormData();
      form.append("course_id", String(courseId));
      form.append("input", JSON.stringify(payload));
      files.forEach((file) => form.append("files", file));
      const response = await fetch(`/api/tools/${state.activeTool.slug}/run-with-attachments`, { method: "POST", headers: authHeaders(), body: form });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || "Document-backed module request failed");
      }
      data = await response.json();
    } else {
      data = await api(`/api/tools/${state.activeTool.slug}/run`, { method: "POST", body: JSON.stringify({ course_id: courseId, input: payload }) });
    }
    $("#toolResult").textContent = JSON.stringify(data.result, null, 2);
    $("#toolResult").classList.remove("hidden");
    toast(`${state.activeTool.name} contract completed in ${data.source} mode`);
    await loadOverview();
  } catch (error) { toast(error.message, true); } finally { button.disabled = false; button.innerHTML = 'Run integration stub <span>✦</span>'; }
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
$("#assignAdvisorBtn").onclick = async () => { await loadPeople(); $("#advisorDialog").showModal(); };
$("#advisorForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/advisors/assignments", { method: "POST", body: JSON.stringify({ advisor_id: Number($("#advisorSelect").value), student_id: Number($("#advisorStudentSelect").value) }) });
    $("#advisorDialog").close();
    toast("Academic advisor assigned");
  } catch (error) { toast(error.message, true); }
};
$("#userForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/users", { method: "POST", body: JSON.stringify({ full_name: $("#newName").value, email: $("#newEmail").value, password: $("#newPassword").value, role: $("#newRole").value }) });
    $("#userDialog").close();
    event.target.reset();
    toast("Account created");
    await Promise.all([loadPeople(), loadOverview()]);
  } catch (error) { toast(error.message, true); }
};

$("#addCourseBtn").onclick = () => $("#courseDialog").showModal();
$("#courseForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("/api/courses", { method: "POST", body: JSON.stringify({ code: $("#courseCode").value, title: $("#courseTitle").value, description: $("#courseDescription").value }) });
    $("#courseDialog").close();
    event.target.reset();
    toast("Course created");
    await Promise.all([loadCourses(), loadOverview()]);
    await loadMaterials();
  } catch (error) { toast(error.message, true); }
};

$("#materialCourse").onchange = loadMaterials;
$("#searchKnowledgeBtn").onclick = () => searchKnowledge().catch((error) => toast(error.message, true));
$("#knowledgeQuery").onkeydown = (event) => { if (event.key === "Enter") { event.preventDefault(); searchKnowledge().catch((error) => toast(error.message, true)); } };
$("#uploadMaterialBtn").onclick = async () => { try { await uploadMaterial(); } catch (error) { toast(error.message, true); } };
$("#manageEnrollmentBtn").onclick = async () => { await loadPeople(); await loadEnrollments(); $("#enrollmentDialog").showModal(); };
$("#enrollmentCourse").onchange = loadEnrollments;
$("#enrollmentForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api(`/api/courses/${$("#enrollmentCourse").value}/students`, { method: "POST", body: JSON.stringify({ student_id: Number($("#enrollmentStudent").value) }) });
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

(async () => { if (state.token) { try { await enterApp(); } catch { logout(); } } })();
