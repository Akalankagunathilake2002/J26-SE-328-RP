-- C04 scheduled interviews (29 Nov 2026): a company invites an applicant to a Skillaro AI interview at a set
-- time, with a Google Meet link (services/interview-service/app/api/v1/invitation_router.py). The application
-- lives in job_market (C01); its id and the student's account id are kept here as values. Owner: interview_svc.
--
-- setup.sql runs this file. To add it to a database made before 29 Nov 2026, run it as the Neon owner:
--   psql "$NEON_OWNER_URL" -X -f infrastructure/neon/migrations/2026-11-29-c04-interview-invitations.sql
-- Safe to run again (IF NOT EXISTS). The interview service also creates it at startup.

\set ON_ERROR_STOP on
SET ROLE interview_svc;
CREATE TABLE IF NOT EXISTS interview.interview_invitations (
	id UUID NOT NULL, 
	application_id UUID NOT NULL, 
	company_user_id UUID NOT NULL, 
	company_name VARCHAR(200) NOT NULL, 
	company_email VARCHAR(254), 
	candidate_student_id UUID NOT NULL, 
	candidate_name VARCHAR(120) NOT NULL, 
	candidate_email VARCHAR(254) NOT NULL, 
	job_title VARCHAR(200) NOT NULL, 
	target_role VARCHAR(100) NOT NULL, 
	experience_level VARCHAR(50) NOT NULL, 
	duration_minutes INTEGER NOT NULL, 
	scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	note TEXT, 
	meet_link TEXT, 
	calendar_event_id VARCHAR(200), 
	status VARCHAR(20) NOT NULL, 
	session_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(session_id) REFERENCES interview.interview_sessions (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_interview_invitations_application_id ON interview.interview_invitations (application_id);
CREATE INDEX IF NOT EXISTS ix_interview_invitations_candidate_student_id ON interview.interview_invitations (candidate_student_id);
CREATE INDEX IF NOT EXISTS ix_interview_invitations_company_user_id ON interview.interview_invitations (company_user_id);
-- The interview recording, stored in the Skillaro Google account's Drive (only the company can watch it)
ALTER TABLE interview.interview_invitations
    ADD COLUMN IF NOT EXISTS recording_file_id VARCHAR(200),
    ADD COLUMN IF NOT EXISTS recording_mime VARCHAR(100),
    ADD COLUMN IF NOT EXISTS recording_bytes INTEGER,
    ADD COLUMN IF NOT EXISTS recording_seconds INTEGER,
    ADD COLUMN IF NOT EXISTS recording_uploaded_at TIMESTAMPTZ;
RESET ROLE;
