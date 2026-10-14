-- Fresh IALP project only. No account data or credentials in this snapshot.
CREATE SCHEMA ialp;
REVOKE ALL ON SCHEMA ialp FROM PUBLIC, anon, authenticated;
SET search_path TO ialp, public;
CREATE TYPE role AS ENUM ('ADMIN', 'TEACHER', 'STUDENT', 'ADVISOR');

CREATE TYPE activitykind AS ENUM ('ASSIGNMENT', 'QUIZ', 'PROJECT');

CREATE TABLE users (
	id SERIAL NOT NULL,
	email VARCHAR(255) NOT NULL,
	username VARCHAR(80),
	full_name VARCHAR(160) NOT NULL,
	password_hash VARCHAR(255) NOT NULL,
	role role NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_by_id INTEGER,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(created_by_id) REFERENCES users (id)
);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE llm_preferences (
	user_id INTEGER NOT NULL,
	provider VARCHAR(20) NOT NULL,
	model VARCHAR(200) NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE cloud_ai_settings (
	id INTEGER NOT NULL,
	enabled BOOLEAN NOT NULL,
	text_model VARCHAR(100) NOT NULL,
	vision_model VARCHAR(100) NOT NULL,
	vision_provider VARCHAR(20) DEFAULT 'auto' NOT NULL,
	local_vision_model VARCHAR(200) DEFAULT '' NOT NULL,
	api_key_encrypted TEXT,
	updated_by_id INTEGER,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(updated_by_id) REFERENCES users (id)
);

CREATE TABLE assistant_preferences (
	user_id INTEGER NOT NULL,
	response_style VARCHAR(24) NOT NULL,
	learning_preference VARCHAR(300) NOT NULL,
	memory_enabled BOOLEAN NOT NULL,
	memory_notes VARCHAR(300) NOT NULL,
	language VARCHAR(24) NOT NULL,
	explanation_level VARCHAR(24) NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE sessions (
	id SERIAL NOT NULL,
	token_hash VARCHAR(64) NOT NULL,
	user_id INTEGER NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_sessions_token_hash ON sessions (token_hash);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE TABLE courses (
	id SERIAL NOT NULL,
	code VARCHAR(32) NOT NULL,
	title VARCHAR(180) NOT NULL,
	description TEXT NOT NULL,
	teacher_id INTEGER NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(teacher_id) REFERENCES users (id)
);

CREATE INDEX ix_courses_teacher_id ON courses (teacher_id);

CREATE UNIQUE INDEX ix_courses_code ON courses (code);

CREATE TABLE student_profiles (
	student_id INTEGER NOT NULL,
	knowledge_state JSON NOT NULL,
	dropout_risk FLOAT NOT NULL,
	engagement_index FLOAT NOT NULL,
	learning_style VARCHAR(80),
	webcam_consent BOOLEAN NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (student_id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE advisor_assignments (
	id SERIAL NOT NULL,
	advisor_id INTEGER NOT NULL,
	student_id INTEGER NOT NULL,
	assigned_by_id INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (advisor_id, student_id),
	FOREIGN KEY(advisor_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(assigned_by_id) REFERENCES users (id)
);

CREATE INDEX ix_advisor_assignments_student_id ON advisor_assignments (student_id);

CREATE INDEX ix_advisor_assignments_assigned_by_id ON advisor_assignments (assigned_by_id);

CREATE INDEX ix_advisor_assignments_advisor_id ON advisor_assignments (advisor_id);

CREATE TABLE risk_assessments (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	requested_by_id INTEGER NOT NULL,
	feature_snapshot JSON NOT NULL,
	risk_probability FLOAT NOT NULL,
	risk_level VARCHAR(16) NOT NULL,
	warning_triggered BOOLEAN NOT NULL,
	explanations JSON NOT NULL,
	model_version VARCHAR(120) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(requested_by_id) REFERENCES users (id)
);

CREATE INDEX ix_risk_assessments_requested_by_id ON risk_assessments (requested_by_id);

CREATE INDEX ix_risk_assessments_risk_level ON risk_assessments (risk_level);

CREATE INDEX ix_risk_assessments_student_created ON risk_assessments (student_id, created_at);

CREATE INDEX ix_risk_assessments_created_at ON risk_assessments (created_at);

CREATE INDEX ix_risk_assessments_student_id ON risk_assessments (student_id);

CREATE TABLE web_tasks (
	id VARCHAR(32) NOT NULL,
	user_id INTEGER NOT NULL,
	status VARCHAR(16) NOT NULL,
	output JSON NOT NULL,
	error TEXT,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_web_tasks_user_id ON web_tasks (user_id);

CREATE INDEX ix_web_tasks_status ON web_tasks (status);

CREATE TABLE audit_logs (
	id SERIAL NOT NULL,
	actor_id INTEGER,
	action VARCHAR(100) NOT NULL,
	target_type VARCHAR(80) NOT NULL,
	target_id VARCHAR(80),
	details JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE INDEX ix_audit_logs_created ON audit_logs (created_at);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id);

CREATE TABLE experiment_assignments (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	experiment VARCHAR(100) NOT NULL,
	variant VARCHAR(40) NOT NULL,
	assigned_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (student_id, experiment),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_experiment_assignments_experiment ON experiment_assignments (experiment);

CREATE INDEX ix_experiment_assignments_variant ON experiment_assignments (variant);

CREATE INDEX ix_experiment_assignments_student_id ON experiment_assignments (student_id);

CREATE TABLE enrollments (
	id SERIAL NOT NULL,
	course_id INTEGER NOT NULL,
	student_id INTEGER NOT NULL,
	enrolled_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (course_id, student_id),
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_enrollments_student_id ON enrollments (student_id);

CREATE INDEX ix_enrollments_course_id ON enrollments (course_id);

CREATE TABLE content_documents (
	id SERIAL NOT NULL,
	course_id INTEGER NOT NULL,
	uploaded_by_id INTEGER NOT NULL,
	original_name VARCHAR(255) NOT NULL,
	storage_key VARCHAR(255),
	mime_type VARCHAR(120),
	size_bytes INTEGER NOT NULL,
	checksum_sha256 VARCHAR(64),
	is_visible BOOLEAN NOT NULL,
	status VARCHAR(32) NOT NULL,
	chunk_count INTEGER NOT NULL,
	embedding_status VARCHAR(32) NOT NULL,
	extracted_characters INTEGER NOT NULL,
	image_count INTEGER NOT NULL,
	visual_status VARCHAR(32) NOT NULL,
	visual_detail TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(uploaded_by_id) REFERENCES users (id),
	UNIQUE (storage_key)
);

CREATE INDEX ix_content_documents_course_id ON content_documents (course_id);

CREATE INDEX ix_content_documents_course_visibility_status ON content_documents (course_id, is_visible, status);

CREATE TABLE academic_activities (
	id SERIAL NOT NULL,
	course_id INTEGER NOT NULL,
	created_by_id INTEGER NOT NULL,
	kind activitykind NOT NULL,
	title VARCHAR(180) NOT NULL,
	description TEXT NOT NULL,
	due_at TIMESTAMP WITH TIME ZONE NOT NULL,
	max_points FLOAT,
	is_published BOOLEAN NOT NULL,
	is_archived BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(created_by_id) REFERENCES users (id)
);

CREATE INDEX ix_academic_activities_is_published ON academic_activities (is_published);

CREATE INDEX ix_academic_activities_course_due ON academic_activities (course_id, due_at);

CREATE INDEX ix_academic_activities_course_id ON academic_activities (course_id);

CREATE INDEX ix_academic_activities_kind ON academic_activities (kind);

CREATE INDEX ix_academic_activities_is_archived ON academic_activities (is_archived);

CREATE INDEX ix_academic_activities_created_by_id ON academic_activities (created_by_id);

CREATE INDEX ix_academic_activities_due_at ON academic_activities (due_at);

CREATE TABLE ai_jobs (
	id SERIAL NOT NULL,
	module VARCHAR(64) NOT NULL,
	requested_by_id INTEGER NOT NULL,
	course_id INTEGER,
	status VARCHAR(32) NOT NULL,
	input_data JSON NOT NULL,
	output_data JSON NOT NULL,
	latency_ms INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(requested_by_id) REFERENCES users (id),
	FOREIGN KEY(course_id) REFERENCES courses (id)
);

CREATE INDEX ix_ai_jobs_requested_by_id ON ai_jobs (requested_by_id);

CREATE INDEX ix_ai_jobs_requester_created ON ai_jobs (requested_by_id, created_at);

CREATE INDEX ix_ai_jobs_module ON ai_jobs (module);

CREATE TABLE course_concepts (
	id SERIAL NOT NULL,
	course_id INTEGER NOT NULL,
	name VARCHAR(160) NOT NULL,
	description TEXT NOT NULL,
	prerequisites JSON NOT NULL,
	default_difficulty FLOAT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (course_id, name),
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_course_concepts_course_id ON course_concepts (course_id);

CREATE TABLE learning_interactions (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER,
	module VARCHAR(64) NOT NULL,
	event_type VARCHAR(80) NOT NULL,
	concept VARCHAR(160),
	score FLOAT,
	details JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_learning_interactions_student_id ON learning_interactions (student_id);

CREATE INDEX ix_learning_interactions_event_type ON learning_interactions (event_type);

CREATE INDEX ix_learning_interactions_student_created ON learning_interactions (student_id, created_at);

CREATE INDEX ix_learning_interactions_course_id ON learning_interactions (course_id);

CREATE INDEX ix_learning_interactions_module ON learning_interactions (module);

CREATE TABLE recommendation_events (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	strategy VARCHAR(40) NOT NULL,
	variant VARCHAR(40) NOT NULL,
	recommendations JSON NOT NULL,
	selected_concept VARCHAR(160),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_recommendation_events_student_id ON recommendation_events (student_id);

CREATE INDEX ix_recommendation_events_variant ON recommendation_events (variant);

CREATE INDEX ix_recommendation_student_created ON recommendation_events (student_id, created_at);

CREATE INDEX ix_recommendation_events_course_id ON recommendation_events (course_id);

CREATE TABLE tutor_messages (
	id SERIAL NOT NULL,
	session_key VARCHAR(64) NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	role VARCHAR(20) NOT NULL,
	content TEXT NOT NULL,
	citations JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_tutor_messages_course_id ON tutor_messages (course_id);

CREATE INDEX ix_tutor_messages_student_id ON tutor_messages (student_id);

CREATE INDEX ix_tutor_messages_student_course_created ON tutor_messages (student_id, course_id, created_at);

CREATE INDEX ix_tutor_messages_session_key ON tutor_messages (session_key);

CREATE TABLE adaptive_responses (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	concept VARCHAR(160) NOT NULL,
	item_id VARCHAR(120) NOT NULL,
	difficulty FLOAT NOT NULL,
	correct BOOLEAN NOT NULL,
	ability_after FLOAT NOT NULL,
	standard_error FLOAT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_adaptive_responses_student_id ON adaptive_responses (student_id);

CREATE INDEX ix_adaptive_responses_course_id ON adaptive_responses (course_id);

CREATE INDEX ix_adaptive_student_concept_created ON adaptive_responses (student_id, concept, created_at);

CREATE TABLE engagement_observations (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER,
	engagement_index FLOAT NOT NULL,
	status VARCHAR(24) NOT NULL,
	dimensions JSON NOT NULL,
	signals_used JSON NOT NULL,
	model_version VARCHAR(120) NOT NULL,
	image_retained BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_engagement_observations_course_id ON engagement_observations (course_id);

CREATE INDEX ix_engagement_observations_student_id ON engagement_observations (student_id);

CREATE INDEX ix_engagement_student_created ON engagement_observations (student_id, created_at);

CREATE INDEX ix_engagement_observations_status ON engagement_observations (status);

CREATE TABLE assistant_conversations (
	id VARCHAR(32) NOT NULL,
	user_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	title VARCHAR(100) NOT NULL,
	context_job_id INTEGER,
	context_document_ids JSON,
	context_attachment_ids JSON,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(context_job_id) REFERENCES ai_jobs (id) ON DELETE SET NULL
);

CREATE INDEX ix_assistant_conversations_owner_course_updated ON assistant_conversations (user_id, course_id, updated_at);

CREATE TABLE study_resource_visits (
	user_id INTEGER NOT NULL,
	document_id INTEGER NOT NULL,
	visited_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (user_id, document_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(document_id) REFERENCES content_documents (id) ON DELETE CASCADE
);

CREATE INDEX ix_study_resource_visits_visited_at ON study_resource_visits (visited_at);

CREATE TABLE content_chunks (
	id SERIAL NOT NULL,
	document_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	ordinal INTEGER NOT NULL,
	text TEXT NOT NULL,
	char_count INTEGER NOT NULL,
	topic_label VARCHAR(160),
	bloom_level VARCHAR(32),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (document_id, ordinal),
	FOREIGN KEY(document_id) REFERENCES content_documents (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
);

CREATE INDEX ix_content_chunks_document_id ON content_chunks (document_id);

CREATE INDEX ix_content_chunks_topic_label ON content_chunks (topic_label);

CREATE INDEX ix_content_chunks_course_document ON content_chunks (course_id, document_id);

CREATE INDEX ix_content_chunks_course_id ON content_chunks (course_id);

CREATE TABLE ai_job_attachments (
	id SERIAL NOT NULL,
	job_id INTEGER NOT NULL,
	original_name VARCHAR(255) NOT NULL,
	storage_key VARCHAR(255) NOT NULL,
	mime_type VARCHAR(120) NOT NULL,
	size_bytes INTEGER NOT NULL,
	checksum_sha256 VARCHAR(64) NOT NULL,
	extracted_characters INTEGER NOT NULL,
	section_count INTEGER NOT NULL,
	image_count INTEGER NOT NULL,
	status VARCHAR(32) NOT NULL,
	visual_status VARCHAR(32) NOT NULL,
	visual_detail TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(job_id) REFERENCES ai_jobs (id) ON DELETE CASCADE,
	UNIQUE (storage_key)
);

CREATE INDEX ix_ai_job_attachments_job_id ON ai_job_attachments (job_id);

CREATE TABLE student_concept_states (
	id SERIAL NOT NULL,
	student_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	concept_id INTEGER NOT NULL,
	mastery FLOAT NOT NULL,
	ability FLOAT NOT NULL,
	standard_error FLOAT NOT NULL,
	attempts INTEGER NOT NULL,
	correct_responses INTEGER NOT NULL,
	last_score FLOAT,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (student_id, concept_id),
	FOREIGN KEY(student_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(concept_id) REFERENCES course_concepts (id) ON DELETE CASCADE
);

CREATE INDEX ix_student_concept_course ON student_concept_states (student_id, course_id);

CREATE INDEX ix_student_concept_states_student_id ON student_concept_states (student_id);

CREATE INDEX ix_student_concept_states_concept_id ON student_concept_states (concept_id);

CREATE INDEX ix_student_concept_states_course_id ON student_concept_states (course_id);

CREATE TABLE model_feedback (
	id SERIAL NOT NULL,
	job_id INTEGER NOT NULL,
	reviewer_id INTEGER NOT NULL,
	module VARCHAR(64) NOT NULL,
	approved BOOLEAN NOT NULL,
	corrected_score FLOAT,
	notes TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(job_id) REFERENCES ai_jobs (id) ON DELETE CASCADE,
	FOREIGN KEY(reviewer_id) REFERENCES users (id)
);

CREATE INDEX ix_model_feedback_module_created ON model_feedback (module, created_at);

CREATE INDEX ix_model_feedback_reviewer_id ON model_feedback (reviewer_id);

CREATE INDEX ix_model_feedback_job_id ON model_feedback (job_id);

CREATE INDEX ix_model_feedback_module ON model_feedback (module);

CREATE TABLE assistant_messages (
	id SERIAL NOT NULL,
	user_id INTEGER NOT NULL,
	course_id INTEGER NOT NULL,
	conversation_id VARCHAR(32),
	role VARCHAR(12) NOT NULL,
	content TEXT NOT NULL,
	tool_slug VARCHAR(64),
	result JSON,
	source VARCHAR(32),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE,
	FOREIGN KEY(conversation_id) REFERENCES assistant_conversations (id) ON DELETE CASCADE
);

CREATE INDEX ix_assistant_messages_user_course_created ON assistant_messages (user_id, course_id, created_at);

CREATE INDEX ix_assistant_messages_user_id ON assistant_messages (user_id);

CREATE INDEX ix_assistant_messages_course_id ON assistant_messages (course_id);

CREATE INDEX ix_assistant_messages_conversation_id ON assistant_messages (conversation_id);

CREATE INDEX ix_users_created_by_id ON users (created_by_id);
CREATE INDEX ix_cloud_ai_settings_updated_by_id ON cloud_ai_settings (updated_by_id);
CREATE INDEX ix_ai_jobs_course_id ON ai_jobs (course_id);
CREATE INDEX ix_assistant_conversations_course_id ON assistant_conversations (course_id);
CREATE INDEX ix_assistant_conversations_context_job_id ON assistant_conversations (context_job_id);
CREATE INDEX ix_content_documents_uploaded_by_id ON content_documents (uploaded_by_id);
CREATE INDEX ix_study_resource_visits_document_id ON study_resource_visits (document_id);

ALTER TABLE ialp.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.advisor_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.assistant_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.cloud_ai_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.courses ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.experiment_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.llm_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.risk_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.student_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.web_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.academic_activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.adaptive_responses ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.ai_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.content_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.course_concepts ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.engagement_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.learning_interactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.recommendation_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.tutor_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.ai_job_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.assistant_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.content_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.model_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.student_concept_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.study_resource_visits ENABLE ROW LEVEL SECURITY;
ALTER TABLE ialp.assistant_messages ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA ialp FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA ialp FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA ialp REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
INSERT INTO storage.buckets (id, name, public, file_size_limit)
VALUES ('ialp-files', 'ialp-files', false, 26214400)
ON CONFLICT (id) DO NOTHING;
