-- Battle of Talingchan (BOT TCG) — PostgreSQL Schema (Phase 1)
-- Idempotent DDL: safe to run multiple times.

CREATE TABLE IF NOT EXISTS cards (
    card_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    card_type TEXT NOT NULL,
    magic_subtype TEXT,
    color TEXT,
    cost INT,
    gem_value INT,
    gem_color TEXT,
    power INT,
    symbol TEXT,
    is_only_one BOOLEAN NOT NULL DEFAULT FALSE,
    is_biased BOOLEAN NOT NULL DEFAULT FALSE,
    is_collab BOOLEAN NOT NULL DEFAULT FALSE,
    raw_text TEXT,
    rule_text_hash TEXT,
    set_code TEXT,
    rarity TEXT,
    image_url TEXT,
    raw_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS card_aliases (
    id SERIAL PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES cards(card_id) ON DELETE CASCADE,
    alias_name TEXT NOT NULL,
    alias_type TEXT NOT NULL CHECK (alias_type IN ('secondary_name', 'shared_main_name')),
    UNIQUE (card_id, alias_name, alias_type)
);

CREATE TABLE IF NOT EXISTS card_keywords (
    card_id TEXT NOT NULL REFERENCES cards(card_id) ON DELETE CASCADE,
    keyword TEXT NOT NULL,
    PRIMARY KEY (card_id, keyword)
);

CREATE TABLE IF NOT EXISTS banlists (
    version TEXT PRIMARY KEY,
    effective_date_th TEXT NOT NULL,
    applies_to_side_deck BOOLEAN NOT NULL DEFAULT TRUE,
    status TEXT NOT NULL DEFAULT 'template',
    rules_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cards_name ON cards (name);
CREATE INDEX IF NOT EXISTS idx_cards_card_type ON cards (card_type);
CREATE INDEX IF NOT EXISTS idx_cards_symbol ON cards (symbol);
CREATE INDEX IF NOT EXISTS idx_cards_set_code ON cards (set_code);
CREATE INDEX IF NOT EXISTS idx_card_aliases_alias_name ON card_aliases (alias_name);
CREATE INDEX IF NOT EXISTS idx_card_keywords_keyword ON card_keywords (keyword);

-- Phase 2: Decks & Tournament Archive

CREATE TABLE IF NOT EXISTS decks (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    archetype TEXT,
    format TEXT NOT NULL DEFAULT 'BO1' CHECK (format IN ('BO1', 'BO3')),
    banlist_version TEXT REFERENCES banlists(version),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS deck_cards (
    deck_id INT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    card_id TEXT NOT NULL REFERENCES cards(card_id),
    zone TEXT NOT NULL CHECK (zone IN ('main', 'life', 'side')),
    quantity INT NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (deck_id, card_id, zone)
);

CREATE TABLE IF NOT EXISTS tournaments (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    event_date DATE NOT NULL,
    tier INT NOT NULL CHECK (tier IN (1, 2, 3)),
    format TEXT NOT NULL CHECK (format IN ('BO1', 'BO3')),
    banlist_version TEXT REFERENCES banlists(version),
    player_count INT,
    location TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tournament_entries (
    id SERIAL PRIMARY KEY,
    tournament_id INT NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    deck_id INT REFERENCES decks(id),
    player_name TEXT NOT NULL,
    placement INT,
    wins INT NOT NULL DEFAULT 0,
    losses INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS matches (
    id SERIAL PRIMARY KEY,
    tournament_id INT NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    entry_a_id INT NOT NULL REFERENCES tournament_entries(id) ON DELETE CASCADE,
    entry_b_id INT NOT NULL REFERENCES tournament_entries(id) ON DELETE CASCADE,
    winner_entry_id INT REFERENCES tournament_entries(id),
    round_number INT NOT NULL,
    score_a INT,
    score_b INT
);

CREATE INDEX IF NOT EXISTS idx_deck_cards_card_id ON deck_cards (card_id);
CREATE INDEX IF NOT EXISTS idx_tournaments_event_date ON tournaments (event_date);
CREATE INDEX IF NOT EXISTS idx_tournament_entries_tournament_id ON tournament_entries (tournament_id);
CREATE INDEX IF NOT EXISTS idx_tournament_entries_deck_id ON tournament_entries (deck_id);
CREATE INDEX IF NOT EXISTS idx_matches_tournament_id ON matches (tournament_id);
