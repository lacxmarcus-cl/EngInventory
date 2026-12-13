-- Schema for EngInventory. Images are NEVER stored here, only their file names.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name     TEXT NOT NULL,
    id_number     TEXT NOT NULL DEFAULT '',
    role          TEXT NOT NULL CHECK (role IN ('Admin','Student','Faculty')),
    salt          BLOB NOT NULL,
    pw_hash       BLOB NOT NULL,
    iterations    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    item_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL,
    manufacturer  TEXT NOT NULL,
    model         TEXT NOT NULL,
    serial_no     TEXT NOT NULL UNIQUE,
    qty_total     INTEGER NOT NULL CHECK (qty_total >= 0),
    qty_available INTEGER NOT NULL CHECK (qty_available >= 0 AND qty_available <= qty_total),
    condition     TEXT NOT NULL,
    location      TEXT NOT NULL,
    date_acquired TEXT NOT NULL,            -- ISO yyyy-mm-dd
    image_file    TEXT NOT NULL DEFAULT ''  -- file name only, e.g. 12_a1b2c3d4.jpg
);

-- Active AND historical loans (returned_at IS NULL => still out)
CREATE TABLE IF NOT EXISTS loans (
    loan_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id          INTEGER NOT NULL,
    item_name        TEXT NOT NULL,          -- snapshot so history survives item deletion
    borrower_id_no   TEXT NOT NULL,
    borrower_name    TEXT NOT NULL,
    borrower_role    TEXT NOT NULL,
    borrower_user    TEXT NOT NULL,          -- username that owns the loan
    purpose          TEXT NOT NULL,
    borrowed_at      TEXT NOT NULL,          -- ISO date
    due_date         TEXT NOT NULL,          -- ISO date
    returned_at      TEXT,
    return_condition TEXT
);
CREATE INDEX IF NOT EXISTS idx_loans_active ON loans(returned_at);

CREATE TABLE IF NOT EXISTS waitlist (
    wait_id        INTEGER PRIMARY KEY AUTOINCREMENT,   -- AUTOINCREMENT id order == FIFO order
    item_id        INTEGER NOT NULL REFERENCES items(item_id) ON DELETE CASCADE,
    borrower_id_no TEXT NOT NULL,
    borrower_name  TEXT NOT NULL,
    borrower_role  TEXT NOT NULL,
    borrower_user  TEXT NOT NULL,
    purpose        TEXT NOT NULL,
    due_date       TEXT NOT NULL,
    queued_at      TEXT NOT NULL
);

-- Messages for the "notification board" (who was promoted from a waitlist)
CREATE TABLE IF NOT EXISTS notifications (
    note_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT NOT NULL,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    seen       INTEGER NOT NULL DEFAULT 0
);
