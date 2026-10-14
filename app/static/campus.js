/* Only academic metadata crosses this connection. Browser never receives a Supabase JWT. */
(() => {
  let records = {}, page = 0, profile = null, busy = false;
  const note = message => { $('#campusStatus').textContent = message; };
  const options = (selector, entries) => $$(selector).forEach(select => {
    const selected = select.value;
    select.replaceChildren(new Option('Choose…', ''), ...entries.map(row => new Option(row.label, row.id)));
    if (entries.some(row => String(row.id) === selected)) select.value = selected;
  });
  async function run(action) {
    if (busy) return;
    busy = true;
    $$('#campusPage button').forEach(button => button.disabled = true);
    try { await action(); }
    catch (error) { note(error.message); }
    finally { busy = false; $$('#campusPage button').forEach(button => button.disabled = false); }
  }
  function render() {
    const admin = profile?.active && profile.role === 'admin';
    const lecturer = profile?.active && profile.role === 'lecturer';
    $('#campusAdminTools').classList.toggle('hidden', !admin);
    $('#campusLecturerTools').classList.toggle('hidden', !(admin || lecturer));
    const people = records.profiles || [], courses = records.courses || [];
    const teachers = people.filter(person => person.active && person.role === 'lecturer');
    options('#campusLecturer', teachers.map(person => ({id:person.id,label:person.full_name})));
    options('#campusAdvisingLecturer', teachers.filter(person => person.can_advise).map(person => ({id:person.id,label:person.full_name})));
    options('.campus-students', people.filter(person => person.active && person.role === 'student').map(person => ({id:person.id,label:person.full_name})));
    options('.campus-courses', courses.map(course => ({id:course.id,label:`${course.code} · ${course.title}`})));
    options('.campus-managed-courses', courses.filter(course => admin || course.lecturer_id === profile?.id).map(course => ({id:course.id,label:`${course.code} · ${course.title}`})));
    $('#campusCourseList').innerHTML = courses.length ? courses.map(course => {
      const deadlines = (records.activities || []).filter(row => row.course_id === course.id);
      const resources = (records.resources || []).filter(row => row.course_id === course.id);
      return `<article class="panel campus-course"><span class="course-code">${escapeHtml(course.code)}</span><h3>${escapeHtml(course.title)}</h3><p>${escapeHtml(course.description || '')}</p><h4>Deadlines</h4>${deadlines.map(row => `<p>${escapeHtml(row.title)} · ${escapeHtml(new Date(row.due_at).toLocaleString())}</p>`).join('') || '<p class="muted">No published deadlines on this page.</p>'}<h4>Lecture resources</h4>${resources.map(row => {
        let url; try { url = new URL(row.resource_url); } catch { return ''; }
        if (url.protocol !== 'https:' || url.username || url.password) return '';
        return `<p><a href="${escapeHtml(url.href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(row.title)}</a></p>`;
      }).join('') || '<p class="muted">No shared resource links on this page.</p>'}</article>`;
    }).join('') : '<div class="empty-state">No courses available. An administrator must approve your account and assign or enrol you.</div>';
    $('#campusPeople').innerHTML = admin ? people.map(person => `<form class="campus-person" data-campus-person="${escapeHtml(person.id)}"><strong>${escapeHtml(person.full_name)}</strong><span class="muted">${escapeHtml(person.id)}</span><label>Role<select name="role">${['student','lecturer','admin'].map(role => `<option value="${role}" ${role === person.role ? 'selected' : ''}>${escapeHtml(role)}</option>`).join('')}</select></label><label><input name="active" type="checkbox" ${person.active ? 'checked' : ''}> Approved / active</label><label><input name="can_advise" type="checkbox" ${person.can_advise ? 'checked' : ''}> Advising permission (lecturer)</label><button class="secondary" type="submit">Save permissions</button></form>`).join('') : '';
  }
  async function refresh(append = false) {
    const status = await api('/api/campus/status');
    profile = status.profile?.[0] || null;
    $('#campusDisconnect').classList.toggle('hidden', !status.connected);
    $('#campusWorkspace').classList.toggle('hidden', !status.connected);
    if (!status.connected) { records = {}; profile = null; note('Not connected. Sign in with your own campus account.'); return; }
    const result = await api(`/api/campus/records?page=${page}`);
    if (!append) records = result.records;
    else for (const [kind, rows] of Object.entries(result.records)) {
      const key = row => row.id || `${row.course_id || row.lecturer_id}:${row.student_id}`;
      records[kind] = [...new Map([...(records[kind] || []), ...rows].map(row => [key(row), row])).values()];
    }
    render();
    note(profile?.active ? `Connected as ${profile.full_name} · ${profile.role}${profile.can_advise ? ' · Advising' : ''}. Database permissions apply to every request.` : 'Account is pending approval. Ask your administrator to approve it; local demo accounts cannot grant cloud access.');
  }
  window.loadCampus = () => run(() => { page = 0; return refresh(); });
  $('#campusConnectForm').onsubmit = event => {
    event.preventDefault();
    run(async () => {
      try {
        await api('/api/campus/connect', {method:'POST',body:JSON.stringify({email:$('#campusEmail').value,password:$('#campusPassword').value,full_name:$('#campusName').value})});
        page = 0; await refresh();
      } finally { $('#campusPassword').value = ''; }
    });
  };
  $('#campusRegister').onclick = () => run(async () => {
    if (!$('#campusConnectForm').reportValidity()) return;
    try {
      const result = await api('/api/campus/register', {method:'POST',body:JSON.stringify({email:$('#campusEmail').value,password:$('#campusPassword').value,full_name:$('#campusName').value})});
      note(result.notice);
    } finally { $('#campusPassword').value = ''; }
  });
  $('#campusDisconnect').onclick = () => run(async () => { await api('/api/campus/disconnect',{method:'POST'}); await refresh(); });
  $('#campusRefresh').onclick = () => run(() => { page = 0; return refresh(); });
  $('#campusNext').onclick = () => run(() => { page++; return refresh(true); });
  $('#campusPeople').addEventListener('submit', event => {
    event.preventDefault();
    const form = event.target.closest('[data-campus-person]');
    if (!form) return;
    run(async () => {
      const role = form.elements.role.value;
      await api(`/api/campus/records/profiles/${form.dataset.campusPerson}`, {method:'PATCH',body:JSON.stringify({role,active:form.elements.active.checked,can_advise:role === 'lecturer' && form.elements.can_advise.checked})});
      page = 0; await refresh();
    });
  });
  for (const [id,kind] of [['campusCourseForm','courses'],['campusEnrolForm','enrolments'],['campusAdvisingForm','advising'],['campusActivityForm','activities'],['campusResourceForm','resources']]) {
    $('#'+id).onsubmit = event => {
      event.preventDefault(); const form = event.target;
      run(async () => {
        const payload = Object.fromEntries(new FormData(form));
        if (payload.course_id) payload.course_id = Number(payload.course_id);
        if (payload.due_at) payload.due_at = new Date(payload.due_at).toISOString();
        await api(`/api/campus/records/${kind}`,{method:'POST',body:JSON.stringify(payload)});
        form.reset(); page = 0; await refresh();
      });
    };
  }
})();
