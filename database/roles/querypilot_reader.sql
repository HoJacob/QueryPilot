-- Run through scripts/provision_reader.py inside its checked owner transaction.
DO $reader$
DECLARE
    db oid := (SELECT oid FROM pg_database WHERE datname=current_database());
    owner_id oid := current_user::regrole;
    reader oid := to_regrole('querypilot_reader');
    dataset oid := to_regnamespace('auction');
    tables text[] := ARRAY['bids','categories','item_categories','items','users'];
BEGIN
    -- Only the dedicated, single-application PostgreSQL 17 layout is supported.
    IF current_database() NOT IN ('querypilot_dev','querypilot_test')
       OR current_user <> current_database() OR session_user <> current_user
       OR NOT EXISTS (SELECT FROM pg_database WHERE oid=db AND datdba=owner_id)
       OR EXISTS (SELECT FROM pg_database WHERE datname NOT IN
                  (current_database(),'postgres','template0','template1'))
       OR EXISTS (SELECT FROM pg_roles WHERE rolname !~ '^pg_'
                  AND rolname NOT IN (current_user,'querypilot_reader'))
       OR EXISTS (SELECT FROM pg_namespace WHERE nspname !~ '^pg_'
                  AND nspname NOT IN ('public','auction','information_schema'))
       OR NOT EXISTS (SELECT FROM pg_namespace WHERE oid=dataset AND nspowner=owner_id)
       OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace)
       OR EXISTS (SELECT FROM pg_proc WHERE pronamespace IN (dataset,'public'::regnamespace))
       OR EXISTS (SELECT FROM pg_default_acl)
       OR EXISTS (SELECT FROM pg_extension WHERE extname <> 'plpgsql')
    THEN RAISE EXCEPTION 'Unexpected dedicated database configuration'; END IF;

    IF (SELECT array_agg(relname::text ORDER BY relname::text COLLATE "C")
        FROM pg_class WHERE relnamespace=dataset AND relkind='r'
        AND relowner=owner_id AND NOT relrowsecurity) IS DISTINCT FROM tables
       OR EXISTS (SELECT FROM pg_class WHERE relnamespace=dataset
                  AND relkind NOT IN ('r','i'))
       OR EXISTS (SELECT FROM pg_class WHERE relnamespace=dataset AND relowner<>owner_id)
    THEN RAISE EXCEPTION 'Unexpected auction tables or ownership'; END IF;

    PERFORM set_config('querypilot.created_reader', (reader IS NULL)::text, true);
    IF reader IS NULL THEN
        CREATE ROLE querypilot_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOINHERIT NOREPLICATION NOBYPASSRLS;
        ALTER ROLE querypilot_reader SET default_transaction_read_only = on;
        ALTER ROLE querypilot_reader SET search_path = pg_catalog, auction;
        reader := 'querypilot_reader'::regrole;
        EXECUTE format('REVOKE CONNECT, CREATE, TEMPORARY ON DATABASE %I FROM PUBLIC',
                       current_database());
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO querypilot_reader',
                       current_database());
        REVOKE CREATE, USAGE ON SCHEMA public FROM PUBLIC;
        GRANT USAGE ON SCHEMA auction TO querypilot_reader;
        GRANT SELECT ON auction.users, auction.items, auction.categories,
            auction.bids, auction.item_categories TO querypilot_reader;
    END IF;

    -- Existing roles are verified only. No repairs, password resets or reassignment.
    IF NOT EXISTS (
        SELECT FROM pg_roles WHERE oid=reader AND rolcanlogin AND NOT
        (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication
         OR rolbypassrls) AND rolvaliduntil IS NULL AND rolconnlimit=-1
        AND cardinality(rolconfig)=2 AND rolconfig @> ARRAY[
            'default_transaction_read_only=on','search_path=pg_catalog, auction'])
       OR EXISTS (SELECT FROM pg_db_role_setting WHERE setrole=reader AND setdatabase<>0)
       OR EXISTS (SELECT FROM pg_auth_members WHERE reader IN (roleid,member))
       OR EXISTS (SELECT FROM pg_shdepend WHERE refclassid='pg_authid'::regclass
                  AND refobjid=reader AND deptype='o')
       OR NOT has_database_privilege(reader,db,'CONNECT')
       OR has_database_privilege(reader,db,'TEMP,CREATE,CONNECT WITH GRANT OPTION')
       OR NOT has_schema_privilege(reader,dataset,'USAGE')
       OR has_schema_privilege(reader,dataset,'CREATE,USAGE WITH GRANT OPTION')
       OR has_schema_privilege(reader,'public','CREATE,USAGE')
       OR EXISTS (SELECT FROM pg_database d, aclexplode(coalesce(d.datacl,
                     acldefault('d',d.datdba))) a WHERE d.oid=db AND a.grantee=0)
       OR EXISTS (SELECT FROM pg_namespace n, aclexplode(n.nspacl) a
                  WHERE n.oid=dataset AND a.grantee=0)
    THEN RAISE EXCEPTION 'Unexpected reader attributes, ownership or privileges'; END IF;

    IF EXISTS (
        SELECT FROM pg_class c WHERE relnamespace=dataset AND relkind='r' AND (
            NOT has_table_privilege(reader,c.oid,'SELECT')
            OR has_table_privilege(reader,c.oid,
                'SELECT WITH GRANT OPTION,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
            OR EXISTS (SELECT FROM aclexplode(c.relacl) WHERE grantee=0)
            OR EXISTS (SELECT FROM pg_attribute WHERE attrelid=c.oid AND attacl IS NOT NULL)))
       OR EXISTS (SELECT FROM pg_shdepend WHERE refclassid='pg_authid'::regclass
          AND refobjid=reader AND deptype='a' AND NOT (
            (classid='pg_database'::regclass AND objid=db) OR
            (dbid=db AND classid='pg_namespace'::regclass AND objid=dataset) OR
            (dbid=db AND classid='pg_class'::regclass AND objid IN (
              SELECT oid FROM pg_class WHERE relnamespace=dataset AND relkind='r'))))
    THEN RAISE EXCEPTION 'Unexpected reader object grants'; END IF;
END
$reader$;
