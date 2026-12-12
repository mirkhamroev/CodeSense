-- PostgreSQL rules that the DBML exporter cannot express.
-- A published version may be retired by moving the active pointer. Its successful
-- reconciliation remains true for reviews pinned to that version.
CREATE FUNCTION keep_successful_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status = 'succeeded' AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'Published versions retain their successful reconciliation' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_snapshot_success BEFORE UPDATE OF status ON index_snapshots
  FOR EACH ROW EXECUTE FUNCTION keep_successful_version();
CREATE TRIGGER keep_document_success BEFORE UPDATE OF status ON standards_document_versions
  FOR EACH ROW EXECUTE FUNCTION keep_successful_version();

CREATE FUNCTION require_published_version() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE selected_id uuid := (to_jsonb(NEW)->>TG_ARGV[0])::uuid;
BEGIN
  IF selected_id IS NULL THEN RETURN NEW; END IF;
  IF TG_ARGV[1] = 'snapshot' THEN
    PERFORM 1 FROM index_snapshots WHERE id = selected_id AND status = 'succeeded' FOR SHARE;
  ELSE
    PERFORM 1 FROM standards_document_versions WHERE id = selected_id AND status = 'succeeded' FOR SHARE;
  END IF;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Version must be reconciled before publication or pinning' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER publish_snapshot BEFORE INSERT OR UPDATE OF active_snapshot_id ON repository_index_scopes
  FOR EACH ROW EXECUTE FUNCTION require_published_version('active_snapshot_id', 'snapshot');
CREATE TRIGGER pin_snapshot BEFORE INSERT OR UPDATE OF snapshot_id ON reviews
  FOR EACH ROW EXECUTE FUNCTION require_published_version('snapshot_id', 'snapshot');
CREATE TRIGGER publish_document BEFORE INSERT OR UPDATE OF active_version_id ON standards_documents
  FOR EACH ROW EXECUTE FUNCTION require_published_version('active_version_id', 'document');
CREATE TRIGGER pin_document BEFORE INSERT OR UPDATE OF version_id ON review_standards_versions
  FOR EACH ROW EXECUTE FUNCTION require_published_version('version_id', 'document');

CREATE UNIQUE INDEX approvals_review_action_once ON approvals (review_id, action)
  WHERE patch_id IS NULL;
CREATE UNIQUE INDEX reviews_comparison_once ON reviews
  (project_id, repository_id, base_commit_id, head_commit_id, review_config_hash)
  NULLS NOT DISTINCT;

CREATE FUNCTION validate_export_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM approvals WHERE id = NEW.approval_id AND status = 'approved' FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Export requires an approved decision' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER export_requires_approval BEFORE INSERT OR UPDATE OF approval_id ON exports
  FOR EACH ROW EXECUTE FUNCTION validate_export_approval();

CREATE FUNCTION verify_approval_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'approved' AND NEW.patch_revision_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM sandbox_runs WHERE review_id = NEW.review_id AND patch_id = NEW.patch_id
      AND patch_revision_id = NEW.patch_revision_id AND purpose = 'patch_check' AND status = 'passed'
  ) THEN
    RAISE EXCEPTION 'Approved revision needs a passing check' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER approval_requires_verified_revision BEFORE INSERT OR UPDATE ON approvals
  FOR EACH ROW EXECUTE FUNCTION verify_approval_revision();

CREATE FUNCTION preserve_tested_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW IS DISTINCT FROM OLD THEN
    RAISE EXCEPTION 'Create a new immutable patch revision' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER immutable_patch_revision BEFORE UPDATE ON patch_revisions
  FOR EACH ROW EXECUTE FUNCTION preserve_tested_revision();

CREATE FUNCTION validate_citation_membership() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.source = 'code' THEN
    PERFORM 1 FROM findings f JOIN reviews r ON r.id = f.review_id
      JOIN snapshot_chunks sc ON sc.snapshot_id = r.snapshot_id
      WHERE f.id = NEW.finding_id AND sc.chunk_id = NEW.chunk_id;
  ELSE
    PERFORM 1 FROM findings f JOIN review_standards_versions v ON v.review_id = f.review_id
      JOIN standards_sections s ON s.version_id = v.version_id
      WHERE f.id = NEW.finding_id AND s.id = NEW.section_id;
  END IF;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Citation is outside the reviewed versions' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER citation_membership BEFORE INSERT OR UPDATE ON finding_citations
  FOR EACH ROW EXECUTE FUNCTION validate_citation_membership();
