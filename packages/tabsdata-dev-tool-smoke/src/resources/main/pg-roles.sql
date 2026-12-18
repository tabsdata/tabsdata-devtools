--
-- Copyright 2026 Tabsdata Inc.
--

-- The Postgres roles and database of a tabsdata instance on Snowflake
-- (install guide: Create the Postgres Database, 4. Postgres roles and
-- 5. Database), run as snowflake_admin by `tdd _smoke pg-roles`. One
-- statement per line: each runs on its own, outside a transaction, as
-- CREATE DATABASE requires. `\password tabsdata` becomes the verifier the
-- helper computed, so the plain password never reaches the server.
CREATE ROLE tabsdata LOGIN CREATEROLE CREATEDB;
CREATE ROLE td_across_projects NOLOGIN NOBYPASSRLS;
GRANT td_across_projects TO tabsdata WITH ADMIN OPTION;
GRANT tabsdata TO snowflake_admin;
ALTER ROLE tabsdata PASSWORD '{verifier}';
CREATE DATABASE tabsdata OWNER tabsdata;
