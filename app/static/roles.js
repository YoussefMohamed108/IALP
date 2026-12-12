/* Which features each kind of account sees. The API enforces the same rules,
 * so hiding something here is about a clean interface, not about security.
 *
 * Tags: the account's role (admin, teacher, student, advisor), "advise" for any
 * account with advising permission, and "web"/"desktop" for the deployment.
 * Markup opts in with data-roles="teacher admin"; no attribute = everyone.
 */
const ROLE_LABELS = { admin: "Administrator", teacher: "Lecturer", student: "Student", advisor: "Academic advisor" };

const PAGE_ACCESS = {
  overview: "*",
  courses: "student teacher admin",
  courseDetail: "student teacher admin",
  coursework: "student teacher",
  materials: "student teacher",
  tools: "student teacher",
  people: "teacher admin",
  analytics: "teacher admin",
  advisees: "advise",
  audit: "admin",
  campus: "desktop",
  privacy: "*",
};

// Page names follow each role's own vocabulary.
const PAGE_LABELS = {
  overview: { "*": "Dashboard" },
  courses: { student: "My courses", teacher: "My units", admin: "Units" },
  courseDetail: { "*": "Unit" },
  coursework: { student: "Deadlines", teacher: "Coursework" },
  materials: { student: "Resources", teacher: "Resources" },
  tools: { student: "Study assistant", teacher: "Teaching assistant" },
  people: { teacher: "Students", admin: "Users" },
  analytics: { teacher: "Class insights", admin: "Insights" },
  advisees: { "*": "Advisees" },
  audit: { "*": "Audit log" },
  campus: { "*": "Shared campus" },
  privacy: { "*": "Privacy" },
};

const PAGE_SUBTITLES = {
  courses: {
    student: "The units you are enrolled in.",
    teacher: "Units you teach. Open one to manage its materials, coursework and students.",
    admin: "Every unit on the site. Create units and manage who is enrolled.",
  },
  coursework: {
    student: "Assignments, quizzes and projects across your units.",
    teacher: "Schedule and manage assignments, quizzes and projects for your units.",
  },
  materials: {
    student: "Lecture files shared by your lecturers. Search inside them or study one with the assistant.",
    teacher: "Upload lecture files for your units. Students can open, download and study them.",
  },
  tools: {
    student: "Ask about your course, summarize a lecture or practise with a quiz.",
    teacher: "Draft quizzes and lecture summaries, pre-score answers and check originality.",
  },
  people: {
    teacher: "Students enrolled in your units. Manage enrolments from each unit.",
    admin: "Create accounts, assign roles and connect students with an advisor.",
  },
  analytics: {
    teacher: "Engagement and topic mastery for students in your units. Signals inform teaching; they never decide outcomes.",
    admin: "Engagement and topic mastery across all units.",
  },
};

function roleTags(user) {
  const tags = new Set(user ? [user.role] : []);
  if (user?.can_advise) tags.add("advise");
  tags.add(globalThis.IALP_SPLIT ? "web" : "desktop");
  return tags;
}

function tagsAllow(spec, tags) {
  const wanted = String(spec || "").split(/\s+/).filter(Boolean);
  return !wanted.length || wanted.includes("*") || wanted.some((tag) => tags.has(tag));
}

function canOpenPage(page, user) {
  return Boolean(user) && page in PAGE_ACCESS && tagsAllow(PAGE_ACCESS[page], roleTags(user));
}

function pageLabel(page, user) {
  const labels = PAGE_LABELS[page] || {};
  return labels[user?.role] || labels["*"] || page;
}

function pageSubtitle(page, user) {
  return PAGE_SUBTITLES[page]?.[user?.role] || "";
}

/* Show or hide every [data-roles] element for this account. */
function applyRoleVisibility(user, root = document) {
  const tags = roleTags(user);
  root.querySelectorAll("[data-roles]").forEach((element) => {
    element.classList.toggle("hidden", !tagsAllow(element.dataset.roles, tags));
  });
  root.querySelectorAll("[data-page-label]").forEach((element) => {
    element.textContent = pageLabel(element.dataset.pageLabel, user);
  });
  root.querySelectorAll("[data-page-subtitle]").forEach((element) => {
    element.textContent = pageSubtitle(element.dataset.pageSubtitle, user);
  });
  document.body.dataset.role = user?.role || "";
}

if (typeof module !== "undefined") module.exports = { roleTags, tagsAllow, canOpenPage, pageLabel, PAGE_ACCESS };
