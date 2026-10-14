-- Distributed desktop API: compact academic records only.
-- No model weights, API keys, prompts, lecture bodies, attachments or private chats.
-- Bootstrap the first administrator only in the trusted Supabase dashboard after
-- the owner has signed up through Supabase Auth. Clients cannot promote themselves.
create schema if not exists ialp_acl;
revoke all on schema ialp_acl from public, anon;
grant usage on schema ialp_acl to authenticated;

create table public.ialp_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name varchar(160) not null check (length(trim(full_name)) >= 2),
  role varchar(16) not null default 'student' check (role in ('admin','lecturer','student')),
  active boolean not null default false,
  can_advise boolean not null default false check (not can_advise or role = 'lecturer'),
  created_at timestamptz not null default now()
);
create table public.ialp_courses (
  id bigint generated always as identity primary key,
  code varchar(32) not null unique,
  title varchar(180) not null,
  description varchar(3000) not null default '',
  lecturer_id uuid not null references public.ialp_profiles(id),
  created_at timestamptz not null default now()
);
create index ialp_courses_lecturer on public.ialp_courses(lecturer_id);
create table public.ialp_enrolments (
  course_id bigint not null references public.ialp_courses(id) on delete cascade,
  student_id uuid not null references public.ialp_profiles(id) on delete cascade,
  primary key(course_id,student_id)
);
create index ialp_enrolments_student on public.ialp_enrolments(student_id,course_id);
create table public.ialp_advising (
  lecturer_id uuid not null references public.ialp_profiles(id) on delete cascade,
  student_id uuid not null references public.ialp_profiles(id) on delete cascade,
  primary key(lecturer_id,student_id),
  check(lecturer_id <> student_id)
);
create index ialp_advising_student on public.ialp_advising(student_id);
create table public.ialp_activities (
  id bigint generated always as identity primary key,
  course_id bigint not null references public.ialp_courses(id) on delete cascade,
  kind varchar(16) not null check(kind in ('assignment','quiz','project')),
  title varchar(180) not null,
  description varchar(3000) not null default '',
  due_at timestamptz not null,
  published boolean not null default true,
  created_by uuid not null references public.ialp_profiles(id),
  created_at timestamptz not null default now()
);
create index ialp_activities_course_due on public.ialp_activities(course_id,due_at);
create index ialp_activities_author on public.ialp_activities(created_by);
create table public.ialp_resources (
  id bigint generated always as identity primary key,
  course_id bigint not null references public.ialp_courses(id) on delete cascade,
  title varchar(180) not null,
  resource_url varchar(2000) not null check(resource_url ~ '^https://[^[:space:]]+$'),
  description varchar(1000) not null default '',
  created_by uuid not null references public.ialp_profiles(id),
  created_at timestamptz not null default now()
);
create index ialp_resources_course on public.ialp_resources(course_id);
create index ialp_resources_author on public.ialp_resources(created_by);

-- These internal lookups avoid recursive policies on profile/membership tables.
-- Every lookup binds authorization to auth.uid(); the caller cannot choose an actor.
-- The schema is not exposed to PostgREST. PUBLIC execute is explicitly revoked.
create function ialp_acl.is_admin() returns boolean language sql stable security definer
set search_path = '' as $$
 select auth.uid() is not null and exists(select 1 from public.ialp_profiles p where p.id=auth.uid() and p.active and p.role='admin');
$$;
create function ialp_acl.can_manage(course bigint) returns boolean language sql stable security definer
set search_path = '' as $$
 select auth.uid() is not null and exists(select 1 from public.ialp_profiles p where p.id=auth.uid() and p.active and
   (p.role='admin' or (p.role='lecturer' and exists(select 1 from public.ialp_courses c where c.id=course and c.lecturer_id=p.id))));
$$;
create function ialp_acl.can_read(course bigint) returns boolean language sql stable security definer
set search_path = '' as $$
 select auth.uid() is not null and exists(select 1 from public.ialp_profiles p where p.id=auth.uid() and p.active and
   (ialp_acl.can_manage(course) or (p.role='student' and exists(select 1 from public.ialp_enrolments e where e.course_id=course and e.student_id=p.id))
   or (p.role='lecturer' and p.can_advise and exists(select 1 from public.ialp_advising a join public.ialp_enrolments e on e.student_id=a.student_id where a.lecturer_id=p.id and e.course_id=course))));
$$;
create function ialp_acl.can_see_profile(target uuid) returns boolean language sql stable security definer
set search_path = '' as $$
 select auth.uid() is not null and (target=auth.uid() or ialp_acl.is_admin() or exists(
 select 1 from public.ialp_profiles p where p.id=auth.uid() and p.active and
 ((p.role='lecturer' and exists(select 1 from public.ialp_courses c join public.ialp_enrolments e on e.course_id=c.id where c.lecturer_id=p.id and e.student_id=target))
 or (p.role='lecturer' and p.can_advise and exists(select 1 from public.ialp_advising a where a.lecturer_id=p.id and a.student_id=target))
 or (p.role='student' and exists(select 1 from public.ialp_courses c join public.ialp_enrolments e on e.course_id=c.id where c.lecturer_id=target and e.student_id=p.id)))));
$$;
revoke all on all functions in schema ialp_acl from public, anon;
grant execute on all functions in schema ialp_acl to authenticated;

alter table public.ialp_profiles enable row level security;
alter table public.ialp_courses enable row level security;
alter table public.ialp_enrolments enable row level security;
alter table public.ialp_advising enable row level security;
alter table public.ialp_activities enable row level security;
alter table public.ialp_resources enable row level security;
revoke all on public.ialp_profiles, public.ialp_courses, public.ialp_enrolments, public.ialp_advising, public.ialp_activities, public.ialp_resources from anon;
grant select, insert, update, delete on public.ialp_profiles, public.ialp_courses, public.ialp_enrolments, public.ialp_advising, public.ialp_activities, public.ialp_resources to authenticated;
grant usage on sequence public.ialp_courses_id_seq, public.ialp_activities_id_seq, public.ialp_resources_id_seq to authenticated;

create policy profiles_read on public.ialp_profiles for select to authenticated using (ialp_acl.can_see_profile(id));
create policy profiles_insert on public.ialp_profiles for insert to authenticated with check
  (ialp_acl.is_admin() or (id=(select auth.uid()) and role='student' and not active and not can_advise));
create policy profiles_update on public.ialp_profiles for update to authenticated using ((select ialp_acl.is_admin())) with check ((select ialp_acl.is_admin()));
-- Deactivation, not deletion, is the routine administrative action.
create policy courses_read on public.ialp_courses for select to authenticated using (ialp_acl.can_read(id));
create policy courses_insert on public.ialp_courses for insert to authenticated with check
  ((select ialp_acl.is_admin()) and exists(select 1 from public.ialp_profiles p where p.id=lecturer_id and p.active and p.role='lecturer'));
create policy courses_update on public.ialp_courses for update to authenticated using(ialp_acl.can_manage(id)) with check
  (ialp_acl.can_manage(id) and ((select ialp_acl.is_admin()) or lecturer_id=(select auth.uid())));
create policy courses_delete on public.ialp_courses for delete to authenticated using((select ialp_acl.is_admin()));
create policy enrolments_read on public.ialp_enrolments for select to authenticated using
  ((student_id=(select auth.uid()) and ialp_acl.can_read(course_id)) or ialp_acl.can_manage(course_id));
create policy enrolments_insert on public.ialp_enrolments for insert to authenticated with check
  ((select ialp_acl.is_admin()) and exists(select 1 from public.ialp_profiles p where p.id=student_id and p.active and p.role='student'));
create policy enrolments_delete on public.ialp_enrolments for delete to authenticated using((select ialp_acl.is_admin()));
create policy advising_read on public.ialp_advising for select to authenticated using
  ((select ialp_acl.is_admin()) or (lecturer_id=(select auth.uid()) and exists(select 1 from public.ialp_profiles p where p.id=lecturer_id and p.active and p.can_advise)) or student_id=(select auth.uid()));
create policy advising_insert on public.ialp_advising for insert to authenticated with check
  ((select ialp_acl.is_admin()) and exists(select 1 from public.ialp_profiles p where p.id=lecturer_id and p.active and p.role='lecturer' and p.can_advise)
   and exists(select 1 from public.ialp_profiles p where p.id=student_id and p.active and p.role='student'));
create policy advising_delete on public.ialp_advising for delete to authenticated using((select ialp_acl.is_admin()));
create policy activities_read on public.ialp_activities for select to authenticated using(ialp_acl.can_read(course_id) and (published or ialp_acl.can_manage(course_id)));
create policy activities_insert on public.ialp_activities for insert to authenticated with check(ialp_acl.can_manage(course_id) and created_by=(select auth.uid()));
create policy activities_update on public.ialp_activities for update to authenticated using(ialp_acl.can_manage(course_id)) with check(ialp_acl.can_manage(course_id));
create policy activities_delete on public.ialp_activities for delete to authenticated using(ialp_acl.can_manage(course_id));
create policy resources_read on public.ialp_resources for select to authenticated using(ialp_acl.can_read(course_id));
create policy resources_insert on public.ialp_resources for insert to authenticated with check(ialp_acl.can_manage(course_id) and created_by=(select auth.uid()));
create policy resources_update on public.ialp_resources for update to authenticated using(ialp_acl.can_manage(course_id)) with check(ialp_acl.can_manage(course_id));
create policy resources_delete on public.ialp_resources for delete to authenticated using(ialp_acl.can_manage(course_id));
