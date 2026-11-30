-- Sajha Plate — SQLite Database Schema
-- This file contains all table creation statements for sajha_plate.db
-- The backend (app.py) creates these tables automatically on startup.

-- 1. Users table (donors, NGOs, admin)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    name TEXT NOT NULL,
    organization TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    area TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    status_note TEXT,
    lat REAL,
    lng REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. Food Offers table (donors post surplus food)
CREATE TABLE IF NOT EXISTS food_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    servings INTEGER DEFAULT 10,
    ready_at TEXT,
    pickup_deadline TEXT,
    area TEXT NOT NULL,
    address TEXT NOT NULL,
    storage_notes TEXT,
    allergens TEXT,
    photo_data TEXT,
    lat REAL,
    lng REAL,
    status TEXT NOT NULL DEFAULT 'available',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. Food Needs table (NGOs post food requirements)
CREATE TABLE IF NOT EXISTS food_needs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ngo_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    min_quantity REAL NOT NULL,
    max_quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    needed_by TEXT,
    area TEXT NOT NULL,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 4. Pickup Requests table (NGO requests food from donors)
CREATE TABLE IF NOT EXISTS pickup_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id INTEGER NOT NULL,
    ngo_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    message TEXT,
    pickup_code TEXT,
    actual_qty REAL,
    actual_unit TEXT,
    handover_notes TEXT,
    ngo_greeting TEXT,
    proof_photo_data TEXT,
    record_code TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 5. Donation Records table (completed food donations)
CREATE TABLE IF NOT EXISTS donation_records (
    id TEXT PRIMARY KEY,
    request_id INTEGER NOT NULL UNIQUE,
    offer_id INTEGER NOT NULL,
    donor_id INTEGER NOT NULL,
    ngo_id INTEGER NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    servings INTEGER DEFAULT 0,
    ngo_greeting TEXT,
    proof_photo_data TEXT,
    completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Note: The backend automatically inserts a verified admin account on first startup:
-- Email: admin@sajhaplate.org
-- Password: admin12345
