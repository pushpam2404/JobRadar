CREATE TABLE jobs (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company         text NOT NULL,
    source          text NOT NULL,
    external_id     text NOT NULL,
    title           text NOT NULL,
    url             text NOT NULL,
    department      text,
    employment_type text,
    description_raw text,
    location_raw    text NOT NULL,
    cities          text[] NOT NULL,
    is_remote       boolean NOT NULL,
    india_status    text NOT NULL CHECK (india_status IN ('yes', 'no', 'unclear')),
    posted_at       timestamptz,
    first_seen      timestamptz NOT NULL,
    last_seen       timestamptz NOT NULL,
    closed_at       timestamptz,
    alert_status    text NOT NULL CHECK (alert_status IN ('none', 'pending', 'sent')),
    UNIQUE (company, source, external_id)
);

CREATE TABLE crawl_runs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company     text NOT NULL,
    source      text NOT NULL,
    started_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL,
    status      text NOT NULL CHECK (status IN ('ok', 'suspicious', 'failed')),
    job_count   integer,
    error       text
);
CREATE INDEX ON crawl_runs (company, source, id DESC);

CREATE TABLE job_events (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id     bigint NOT NULL REFERENCES jobs,
    run_id     bigint NOT NULL REFERENCES crawl_runs,
    type       text NOT NULL CHECK (type IN ('opened', 'updated', 'closed', 'reopened')),
    old_values jsonb,
    new_values jsonb,
    at         timestamptz NOT NULL
);
CREATE INDEX ON job_events (job_id, id);

CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'job_events is append-only';
END $$;

CREATE TRIGGER job_events_append_only BEFORE UPDATE OR DELETE ON job_events
    FOR EACH ROW EXECUTE FUNCTION reject_change();
