CREATE TABLE circles (
  code       TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX circles_created_at ON circles (created_at);

CREATE TABLE members (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  circle_code TEXT NOT NULL REFERENCES circles (code) ON DELETE CASCADE,
  nickname    TEXT NOT NULL COLLATE NOCASE,
  emoji       TEXT NOT NULL,
  answers     TEXT NOT NULL,        -- ten digits, 1-5, one per question
  token_hash  TEXT NOT NULL UNIQUE, -- SHA-256 of the member's private token
  UNIQUE (circle_code, nickname)
);
