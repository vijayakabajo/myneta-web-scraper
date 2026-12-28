-- MyNeta (ADR) data for Bharat Manthan. Source: Association for Democratic Reforms, myneta.info
-- Money is stored in rupees. Every amount has a status, because these are all different facts:
--   value  = a figure was declared          nil    = the site says "Nil"
--   blank  = the cell is empty/unknown      hidden = the site showed it only as an image, or a script we could not run
--   bad_scan = ADR was unsure of the figure    not_given = the item is listed without a value
--   unparsed = text we could not read as an amount; the text is kept in the detail column

CREATE TABLE IF NOT EXISTS pages (              -- crawl queue and raw archive
    url            text PRIMARY KEY,
    kind           text NOT NULL,
    election_slug  text,
    section        text,
    status         text NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending','fetched','parsed','failed','skipped')),
    priority       int  NOT NULL DEFAULT 100,
    attempts       int  NOT NULL DEFAULT 0,
    http_status    int,
    error          text,
    hidden_blocks  int  NOT NULL DEFAULT 0,
    body_gz        bytea,
    fetched_at     timestamptz,
    parsed_at      timestamptz
);
ALTER TABLE pages ADD COLUMN IF NOT EXISTS section text;     -- for databases made before sections existed
DROP INDEX IF EXISTS pages_queue_idx;
CREATE INDEX IF NOT EXISTS pages_section_queue_idx ON pages (section, priority, attempts, url) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS pages_section_idx ON pages (section, status);
-- the site links to some elections under two spellings; keep one
CREATE UNIQUE INDEX IF NOT EXISTS pages_one_election_idx ON pages (election_slug) WHERE kind = 'election';
CREATE INDEX IF NOT EXISTS pages_kind_idx  ON pages (kind, status);

CREATE TABLE IF NOT EXISTS sections (           -- what the UI can start, pause and resume
    key          text PRIMARY KEY,              -- election folder, or discovery / expenses / party / bonds
    title        text NOT NULL,
    group_name   text NOT NULL,
    state        text,
    year         int,
    status       text NOT NULL DEFAULT 'idle'
                 CHECK (status IN ('idle','queued','running','paused','done')),
    queued_at    timestamptz,
    finished_at  timestamptz,
    note         text,
    held         boolean NOT NULL DEFAULT false  -- was running or waiting when everything stopped, so "Resume all" restarts it
);
ALTER TABLE sections ADD COLUMN IF NOT EXISTS held boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS elections (
    slug                     text PRIMARY KEY,
    name                     text,
    year                     int,
    constituencies_reported  int,               -- the site's own totals, used to check ours
    candidates_reported      int,
    winners_reported         int
);

CREATE TABLE IF NOT EXISTS constituencies (
    election_slug    text NOT NULL REFERENCES elections ON DELETE CASCADE,
    constituency_id  int  NOT NULL,
    name             text,
    state            text,
    polling_date     date,
    listed_rows      int,                       -- candidate rows readable on the page
    hidden_rows      int,                       -- script-hidden blocks we could not read
    PRIMARY KEY (election_slug, constituency_id)
);

CREATE TABLE IF NOT EXISTS candidates (
    election_slug       text NOT NULL REFERENCES elections ON DELETE CASCADE,
    candidate_id        int  NOT NULL,
    constituency_id     int,
    name                text NOT NULL,
    constituency        text,
    state               text,
    party               text,
    is_winner           boolean,
    age                 int,
    relative_name       text,
    voter_enrolment     text,
    self_profession     text,
    spouse_profession   text,
    education_category  text,
    education_detail    text,
    criminal_cases      int,
    total_assets        numeric(18,2),
    total_assets_status text,
    liabilities         numeric(18,2),
    liabilities_status  text,
    movable_assets_status text,
    assets_match        boolean,                -- every asset row was read and explains total_assets
    person_group_id     text,                   -- the site's link between one person's elections
    photo_url           text,
    readability         jsonb,                  -- the site's note on each affidavit section
    source_url          text,
    scraped_at          timestamptz DEFAULT now(),
    PRIMARY KEY (election_slug, candidate_id)
);
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS assets_match boolean;
CREATE INDEX IF NOT EXISTS candidates_group_idx ON candidates (person_group_id);
CREATE INDEX IF NOT EXISTS candidates_party_idx ON candidates (party);
CREATE INDEX IF NOT EXISTS candidates_const_idx ON candidates (election_slug, constituency_id);

CREATE TABLE IF NOT EXISTS criminal_cases (
    election_slug text NOT NULL, candidate_id int NOT NULL,
    status        text NOT NULL CHECK (status IN ('pending','convicted')),
    row_no        int  NOT NULL,
    fir_no        text, case_no text, court text, ipc_sections text, other_acts text,
    charges_framed text, charges_framed_on text,
    punishment    text, convicted_on text,
    appeal_filed  text, appeal_status text,
    PRIMARY KEY (election_slug, candidate_id, status, row_no),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS charge_summary (
    election_slug text NOT NULL, candidate_id int NOT NULL, row_no int NOT NULL,
    charge_count int, description text,
    PRIMARY KEY (election_slug, candidate_id, row_no),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS declarations (       -- assets and liabilities. No row for an owner means Nil
    election_slug text NOT NULL, candidate_id int NOT NULL,
    section       text NOT NULL,                -- movable_assets | immovable_assets | liabilities
    row_no        int  NOT NULL,
    owner         text NOT NULL,                -- self, spouse, huf, dependent1.., total
    serial        text,
    description   text,
    amount        numeric(18,2),
    amount_status text NOT NULL,
    detail        text,
    PRIMARY KEY (election_slug, candidate_id, section, row_no, owner),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS income_tax_returns (
    election_slug text NOT NULL, candidate_id int NOT NULL,
    relation      text NOT NULL, row_no int NOT NULL,
    pan_given     text, financial_year text, income numeric(18,2), income_status text NOT NULL,
    PRIMARY KEY (election_slug, candidate_id, relation, row_no),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS candidate_facts (    -- profession, income sources, government contracts
    election_slug text NOT NULL, candidate_id int NOT NULL,
    section text NOT NULL, row_no int NOT NULL, label text, value text,
    PRIMARY KEY (election_slug, candidate_id, section, row_no),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS other_elections (
    election_slug text NOT NULL, candidate_id int NOT NULL, row_no int NOT NULL,
    election_name text, assets numeric(18,2), assets_status text, cases int,
    PRIMARY KEY (election_slug, candidate_id, row_no),
    FOREIGN KEY (election_slug, candidate_id) REFERENCES candidates ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS electoral_bonds (
    side text NOT NULL CHECK (side IN ('party','donor')), rank int NOT NULL,
    name text NOT NULL, amount numeric(18,2), amount_status text NOT NULL,
    PRIMARY KEY (side, rank)
);

CREATE TABLE IF NOT EXISTS bond_donations (     -- who gave how much to which party
    party text NOT NULL, rank int NOT NULL,
    donor text NOT NULL, amount numeric(18,2), amount_status text NOT NULL,
    PRIMARY KEY (party, rank)
);

CREATE TABLE IF NOT EXISTS table_rows (         -- every other page type: party finances, expenses, ministers
    url text NOT NULL REFERENCES pages ON DELETE CASCADE,
    table_no int NOT NULL, row_no int NOT NULL,
    cells jsonb NOT NULL,
    PRIMARY KEY (url, table_no, row_no)
);
