-- Run with psql -X -v ON_ERROR_STOP=1 after loading schema.sql in an empty DB.
BEGIN;
CREATE FUNCTION pg_temp.uid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS
  'SELECT lpad(n::text, 32, ''0'')::uuid';
SET LOCAL search_path = public, pg_temp;
CREATE FUNCTION pg_temp.reject(statement text, expected text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  BEGIN
    EXECUTE statement;
  EXCEPTION WHEN OTHERS THEN
    IF SQLSTATE = expected THEN RETURN; END IF;
    RAISE;
  END;
  RAISE EXCEPTION 'Expected SQLSTATE % for %', expected, statement;
END $$;

INSERT INTO users(id,email) VALUES(pg_temp.uid(1),'tester@example.test');
INSERT INTO projects(id,name,owner_id) VALUES(pg_temp.uid(1),'example',pg_temp.uid(1));
INSERT INTO repositories(id,project_id,name,source) VALUES(pg_temp.uid(1),pg_temp.uid(1),'repo','git_remote');
INSERT INTO commits(id,repository_id,sha) SELECT pg_temp.uid(n),pg_temp.uid(1),n::text FROM generate_series(1,2) n;
INSERT INTO index_snapshots(id,repository_id,commit_id,snapshot_object_key,snapshot_checksum)
VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),'snapshot','digest');
SELECT pg_temp.reject($q$INSERT INTO repository_index_scopes VALUES(pg_temp.uid(1),pg_temp.uid(1),'main',pg_temp.uid(1))$q$, '23514');
UPDATE index_snapshots SET status='succeeded';
INSERT INTO repository_index_scopes VALUES(pg_temp.uid(1),pg_temp.uid(1),'main',pg_temp.uid(1));
INSERT INTO reviews(id,project_id,repository_id,snapshot_id,source,head_commit_id,review_config_hash,idempotency_key)
VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),'branch_diff',pg_temp.uid(1),'cfg','key');
SELECT pg_temp.reject($q$UPDATE reviews SET head_commit_id=pg_temp.uid(2)$q$,'23503');
SELECT pg_temp.reject($q$INSERT INTO reviews(id,project_id,repository_id,snapshot_id,source,head_commit_id,review_config_hash,idempotency_key)
SELECT pg_temp.uid(2),project_id,repository_id,snapshot_id,source,head_commit_id,review_config_hash,'other' FROM reviews$q$,'23505');
INSERT INTO standards_documents(id,project_id,title,doc_type) VALUES(pg_temp.uid(1),pg_temp.uid(1),'rules','standard');
INSERT INTO standards_document_versions(id,document_id,version,format,object_key,content_hash)
VALUES(pg_temp.uid(1),pg_temp.uid(1),1,'markdown','rules','hash');
SELECT pg_temp.reject($q$INSERT INTO review_standards_versions VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1))$q$,'23514');
UPDATE standards_document_versions SET status='succeeded';
INSERT INTO review_standards_versions VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1));
INSERT INTO projects(id,name,owner_id) VALUES(pg_temp.uid(2),'another project',pg_temp.uid(1));
INSERT INTO standards_documents(id,project_id,title,doc_type) VALUES(pg_temp.uid(2),pg_temp.uid(2),'other rules','standard');
INSERT INTO standards_document_versions(id,document_id,version,format,object_key,content_hash,status)
VALUES(pg_temp.uid(2),pg_temp.uid(2),1,'markdown','other rules','other hash','succeeded');
SELECT pg_temp.reject($q$INSERT INTO review_standards_versions VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(2),pg_temp.uid(2))$q$,'23503');
INSERT INTO standards_sections(id,version_id,position,content) VALUES(pg_temp.uid(1),pg_temp.uid(1),1,'rule');
INSERT INTO standards_sections(id,version_id,position,content) VALUES(pg_temp.uid(2),pg_temp.uid(2),1,'other rule');
INSERT INTO findings(id,review_id,path,start_line,end_line,severity,category,title,fingerprint,verification)
VALUES(pg_temp.uid(1),pg_temp.uid(1),'a',1,2,'low','bug','finding','fp','confirmed');
SELECT pg_temp.reject($q$UPDATE findings SET confidence=1.1$q$,'23514');
SELECT pg_temp.reject($q$UPDATE findings SET end_line=0$q$,'23514');
INSERT INTO finding_citations(id,finding_id,source,section_id) VALUES(pg_temp.uid(1),pg_temp.uid(1),'standard',pg_temp.uid(1));
SELECT pg_temp.reject($q$UPDATE finding_citations SET section_id=pg_temp.uid(2)$q$,'23514');
SELECT pg_temp.reject($q$UPDATE finding_citations SET chunk_id=pg_temp.uid(1)$q$,'23514');
SELECT pg_temp.reject($q$UPDATE finding_citations SET section_id=NULL$q$,'23514');
INSERT INTO patches(id,finding_id,review_id) VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1));
UPDATE patches SET repair_iterations=3;
SELECT pg_temp.reject($q$UPDATE patches SET repair_iterations=4$q$,'23514');
INSERT INTO patch_revisions(id,patch_id,revision,diff_text,content_hash)
SELECT pg_temp.uid(n),pg_temp.uid(1),n,'diff'||n,'hash'||n FROM generate_series(1,2) n;
SELECT pg_temp.reject($q$UPDATE patch_revisions SET diff_text='changed'$q$,'23514');
INSERT INTO approvals(id,review_id,action) VALUES(pg_temp.uid(1),pg_temp.uid(1),'export_review');
SELECT pg_temp.reject($q$INSERT INTO approvals(id,review_id,action) VALUES(pg_temp.uid(2),pg_temp.uid(1),'export_review')$q$,'23505');
SELECT pg_temp.reject($q$INSERT INTO exports(id,approval_id,target,remote_marker) VALUES(pg_temp.uid(1),pg_temp.uid(1),'download','marker')$q$,'23514');
INSERT INTO approvals(id,review_id,patch_id,patch_revision_id,action)
VALUES(pg_temp.uid(2),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(2),'accept_patch');
INSERT INTO sandbox_runs(id,review_id,snapshot_id,patch_id,patch_revision_id,attempt_key,purpose,image,command,status)
VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1),'patch_check','image','test','passed');
SELECT pg_temp.reject($q$UPDATE sandbox_runs SET timeout_s=0$q$,'23514');
SELECT pg_temp.reject($q$UPDATE sandbox_runs SET patch_revision_id=NULL$q$,'23514');
SELECT pg_temp.reject($q$UPDATE approvals SET status='approved' WHERE id=pg_temp.uid(2)$q$,'23514');
UPDATE approvals SET patch_revision_id=pg_temp.uid(1), status='approved' WHERE id=pg_temp.uid(2);
INSERT INTO exports(id,approval_id,target,remote_marker) VALUES(pg_temp.uid(1),pg_temp.uid(2),'download','marker');
INSERT INTO voice_sessions(id,review_id,user_id) VALUES(pg_temp.uid(1),pg_temp.uid(1),pg_temp.uid(1));
INSERT INTO voice_turns(id,session_id,turn_index,requested_response,status,transcript,answer_text,error_stage)
VALUES(pg_temp.uid(1),pg_temp.uid(1),0,'voice','completed','question','answer','tts');
SELECT pg_temp.reject($q$UPDATE voice_turns SET tts_ms=-1$q$,'23514');
SELECT pg_temp.reject($q$UPDATE voice_turns SET answer_text=NULL$q$,'23514');
SET CONSTRAINTS ALL IMMEDIATE;
ROLLBACK;
