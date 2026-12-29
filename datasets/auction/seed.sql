SET LOCAL TIME ZONE 'UTC';

INSERT INTO auction.users
SELECT id, 'member_' || id,
       (ARRAY['US','US','US','GB','GB','CA','DE','AU','FR','JP'])[1 + id % 10],
       (id * 7919) % 2001,
       timestamptz '2018-01-01 00:00+00' + ((id * 719) % 1600) * interval '1 day'
FROM generate_series(1, 10000) AS u(id)
ORDER BY id;

INSERT INTO auction.categories
SELECT id,
       (ARRAY['Electronics','Collectibles','Furniture','Sports','Books',
              'Art','Clothing','Music','Tools','Toys'])[1 + (id-1)/10]
       || ' / ' ||
       (ARRAY['Vintage','Modern','Limited edition','Handmade','Imported',
              'Classic','Accessories','Sets','Rare','Other'])[1 + (id-1)%10]
FROM generate_series(1, 100) AS c(id)
ORDER BY id;

-- Independently permute exact seller and status quotas, then insert by ID.
WITH ranks AS (
    SELECT id,
           (id * 37 % 100) / 10 AS family,
           row_number() OVER (ORDER BY md5('seller' || id) COLLATE "C", id) - 1 AS s,
           row_number() OVER (ORDER BY md5('status' || id) COLLATE "C", id) AS a,
           (100 + (id::bigint * 7919) % 50000) / 100.0 AS price
    FROM generate_series(1, 100000) AS t(id)
), listings AS (
    SELECT *,
           CASE WHEN a <= 70000 THEN 'closed'
                WHEN a <= 90000 THEN 'active'
                WHEN a <= 95000 THEN 'scheduled'
                ELSE 'cancelled' END AS state,
           timestamptz '2025-01-01 00:00+00' +
           CASE WHEN a <= 70000 OR a > 95000
                     THEN -(8 + id % 365) * interval '1 day'
                WHEN a <= 90000 THEN -(1 + id % 144) * interval '1 hour'
                ELSE (1 + id % 30) * interval '1 day' END AS opening
    FROM ranks
)
INSERT INTO auction.items
SELECT id,
       CASE WHEN s < 30000 THEN 1 + s % 100
            WHEN s < 70500 THEN 101 + (s-30000) % 900
            ELSE 1001 + (s-70500) % 4500 END,
       (ARRAY['Camera','Coin','Chair','Bicycle','Book','Painting','Jacket',
              'Guitar','Drill','Puzzle'])[1 + family]
           || ' #' || id,
       (ARRAY['New in box','Lightly used','Restored','For parts'])[1 + id%4]
           || '. Auction lot ' || id,
       price, CASE WHEN id % 3 = 0 THEN price * 1.5 END,
       opening, opening + interval '7 days', state
FROM listings
ORDER BY id;

-- Nonzero offset ensures distinct categories for the same item.
INSERT INTO auction.item_categories
SELECT id, 1 + (id * 37 + slot * (1 + id % 99)) % 100
FROM generate_series(1, 100000) AS t(id)
CROSS JOIN generate_series(0, 1) AS c(slot)
ORDER BY md5('category' || id || ':' || slot) COLLATE "C", id, slot;

-- 5k x 40, 25k x 8, 20k x 3 and 20k x 2. Other listings have no bids.
WITH eligible AS (
    SELECT *, row_number() OVER (
        ORDER BY md5('activity' || item_id) COLLATE "C", item_id
    ) AS activity
    FROM auction.items WHERE status IN ('active','closed')
), allocations AS (
    SELECT *, CASE WHEN activity <= 5000 THEN 40
                   WHEN activity <= 30000 THEN 8
                   WHEN activity <= 50000 THEN 3 ELSE 2 END AS n
    FROM eligible WHERE activity <= 70000
), offers AS (
    SELECT item_id, seller_id, starting_price, starts_at, ends_at, n, seq,
           row_number() OVER (
               ORDER BY md5('bid' || item_id || ':' || seq) COLLATE "C", item_id, seq
           ) AS id
    FROM allocations CROSS JOIN LATERAL generate_series(1, n) AS b(seq)
)
INSERT INTO auction.bids
SELECT id, item_id,
       1 + (seller_id - 1 + 1 + (item_id::bigint * 7919 + seq * 937) % 9999) % 10000,
       starting_price + seq * (1 + item_id % 25) / 2.0,
       starts_at + (least(ends_at, timestamptz '2025-01-01 00:00+00') - starts_at)
                   * seq / (n + 1)
FROM offers
ORDER BY id;

ANALYZE auction.users;
ANALYZE auction.categories;
ANALYZE auction.items;
ANALYZE auction.item_categories;
ANALYZE auction.bids;
