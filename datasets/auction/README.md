# Auction baseline v1

FR-004 step 4.2 implements the dataset portion of [ADR-0007](../../docs/adr/0007-managed-database-environments.md).
It represents a synthetic marketplace at **2025-01-01 00:00 UTC**. Status is
relative to that snapshot. Use the same reference time for historical queries.

| Table in auction | Rows | Relationships |
| --- | ---: | --- |
| users | 10,000 | Sellers and bidders share one identity space |
| categories | 100 | Ten product families with ten labels each |
| items | 100,000 | Each listing has one seller |
| item_categories | 200,000 | Two distinct categories per listing |
| bids | 500,000 | Each bid references one listing and a different user from its seller |

## Verify locally

From the repository root with the existing local test credentials configured:

```sh
docker compose --profile test up -d --wait postgres-test
uv run --locked --env-file .env pytest -s --durations=5 tests/integration
```

The existing fixture pins the connection to 127.0.0.1 port 5434. Before each
load the test checks the connected endpoint, PostgreSQL 17, database and
session roles (querypilot_test), internal port 5432 and absence of the auction
schema. It verifies the reviewed SQL files against SHA-256 digests, then enables
writes only within a transaction that always rolls back. Review SQL changes
before updating the digests in tests/integration/test_auction_dataset.py.
No local test password means no connection. There is no development fallback.

Both runs check counts, distributions, physical mixing, validated foreign keys,
business rules, index metadata, statistics and public privileges. Reapplying
the schema must fail. Ordered COPY streams are hashed per table and compared
across loads. This verifies equivalent logical content within the same server
configuration. Physical page layout, sampled statistics and plans may vary.
Printed load times include schema creation, seeding and ANALYZE, excluding
verification and rollback.

## Installing a baseline

Installation is a separate, explicit owner operation. Compose startup does
not apply migrations or reset volumes. On an authorized **local** PostgreSQL
17 baseline target, verify the endpoint, database, owner and absence of an
auction schema first. Use a reviewed local connection profile and run the
following from the repository root only when a persistent install is intended.

```sh
psql -X --dbname='service=auction_baseline' --set=ON_ERROR_STOP=1 \
  --single-transaction --file=datasets/auction/schema.sql \
  --file=datasets/auction/seed.sql
```

The profile is a placeholder for an explicitly provisioned local target.
No profile or credentials are shipped. Do not run against development data.
Plain CREATE SCHEMA refuses an existing namespace, including on persistent
volumes. Any error aborts the transaction. Never run seed.sql independently.
Verify counts against the table above before authorizing a new baseline.
For a new dataset revision use a clean target and retain the previous baseline.

The installing owner controls the objects. PUBLIC gets no schema or table
privileges. Future provisioning must grant only schema USAGE and table SELECT
to a restricted non-owner with no inherited write or creation rights. Keep the
owner inaccessible to application sessions. Enforce read-only transactions,
trusted name resolution and resource limits separately. These scripts cannot
prevent owner changes. Never apply experimental changes to this baseline.

## Generation and distributions

PostgreSQL generate_series supplies fixed IDs. Independent salted MD5 orderings
with C collation and ID tie-breakers assign seller quotas, status and bidding
activity. The hashes provide deterministic shuffling. Items load in ID order,
bid IDs follow shuffled bid order, and category pairs load in shuffled order.
The mixing checks inspect consecutive groups of 1,000 rows ordered by ctid
immediately after loading. Physical ordering is not a query result guarantee.

- Sellers 1–100 list 30,000 items, 101–1,000 list 40,500 and 1,001–5,500
  list 29,500. The remaining 4,500 users have no listings.
- 70,000 listings are closed, 20,000 active, 5,000 scheduled and 5,000
  cancelled. All use seven-day windows. Scheduled and cancelled items have
  no bids. Only active and closed items participate in bid allocation.
- 5,000 items receive 40 bids, 25,000 receive eight, 20,000 receive three,
  20,000 receive two and 30,000 receive none. Bids increase over time and
  stop before the earlier of closing time and the snapshot.
- Every third listing has a reserve at 150% of its starting price, rounded to
  cents. The other 66,667 have NULL reserves. Product names follow the first
  category family. Country codes are weighted. ID-based cycles can introduce
  incidental correlations. These are synthetic distributions.

## Access paths and experiment ideas

Five primary keys (including the item/category pair) and unique usernames
and category names create seven indexes. There is deliberately no secondary
index on items.seller_id. Also omitted are items.status, items.ends_at,
bids.item_id, bids.bidder_id, bids.placed_at and the reverse category lookup
on item_categories.category_id. These allow investigation of selective lookups,
common values, ordering, joins and time ranges. All five tables receive ANALYZE.

These examples are hypotheses for future controlled experiments. No timings,
plans or improvements are assumed. Keep statement limits enabled even for the
bounded example. Run only after validation in an authorized isolated environment.

### Seller lookup and primary-key comparison

Investigate a seller index for the first query. The second has an existing
primary-key access path and may need no change.

```sql
SELECT * FROM auction.items WHERE seller_id = 42;
SELECT * FROM auction.items WHERE item_id = 50000;
```

### Bounded rewrite candidate

Limit the outer relation to ten IDs. The inner scan may still be expensive.
Compare to the grouped alternative on the same range, including items with
no bids and NULL highest bids.

```sql
SELECT i.item_id, i.name,
       (SELECT max(b.amount) FROM auction.bids b
        WHERE b.item_id = i.item_id) AS highest_bid
FROM auction.items i
WHERE i.item_id BETWEEN 1 AND 10;

SELECT i.item_id, i.name, max(b.amount) AS highest_bid
FROM auction.items i LEFT JOIN auction.bids b ON b.item_id = i.item_id
WHERE i.item_id BETWEEN 1 AND 10
GROUP BY i.item_id, i.name;
```

### Full-size experimental scenario

The unrestricted correlated form could repeatedly scan 500,000 bids for
100,000 listings. Review the estimated plan and execution budget first.
For the equivalent grouped candidate remove the range filter above.

```sql
SELECT i.item_id, i.name,
       (SELECT max(b.amount) FROM auction.bids b
        WHERE b.item_id = i.item_id) AS highest_bid
FROM auction.items i;
```
