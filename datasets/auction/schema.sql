-- Run both files in one transaction. An existing schema is a hard error.
CREATE SCHEMA auction;
REVOKE ALL ON SCHEMA auction FROM PUBLIC;

CREATE TABLE auction.users (
    user_id integer PRIMARY KEY,
    username text NOT NULL UNIQUE,
    country text NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
    reputation integer NOT NULL CHECK (reputation >= 0),
    created_at timestamptz NOT NULL
);

CREATE TABLE auction.categories (
    category_id integer PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE auction.items (
    item_id integer PRIMARY KEY,
    seller_id integer NOT NULL REFERENCES auction.users,
    name text NOT NULL,
    description text NOT NULL,
    starting_price numeric(12,2) NOT NULL CHECK (starting_price > 0),
    reserve_price numeric(12,2) CHECK (reserve_price >= starting_price),
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL CHECK (ends_at > starts_at),
    status text NOT NULL CHECK (status IN ('scheduled','active','closed','cancelled'))
);

CREATE TABLE auction.item_categories (
    item_id integer NOT NULL REFERENCES auction.items,
    category_id integer NOT NULL REFERENCES auction.categories,
    PRIMARY KEY (item_id, category_id)
);

CREATE TABLE auction.bids (
    bid_id integer PRIMARY KEY,
    item_id integer NOT NULL REFERENCES auction.items,
    bidder_id integer NOT NULL REFERENCES auction.users,
    amount numeric(12,2) NOT NULL CHECK (amount > 0),
    placed_at timestamptz NOT NULL
);

REVOKE ALL ON ALL TABLES IN SCHEMA auction FROM PUBLIC;
