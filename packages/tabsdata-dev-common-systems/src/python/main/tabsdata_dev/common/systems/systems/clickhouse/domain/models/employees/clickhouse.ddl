-- =============================================================
-- ClickHouse DDL — Employees (HR system: departments, employees,
-- assignments, titles, salary history)
-- Executed via the clickhouse-connect SQLAlchemy dialect. ClickHouse
-- has no PK/FK constraints: tables use a MergeTree engine sorted by
-- their natural key, char/varchar map to String, and optional columns
-- are Nullable(T). Dates are Date32: Date starts in 1970, after the
-- model's birth dates. Date32 ends in 2299, so the 9999-01-01 of an
-- open-ended row is stored as 2299-12-31.
-- =============================================================

CREATE TABLE departments (
    dept_no          String,
    dept_name        String
)
ENGINE = MergeTree
ORDER BY dept_no;

CREATE TABLE employees (
    emp_no           Int32,
    birth_date       Date32,
    first_name       String,
    last_name        String,
    gender           String,
    hire_date        Date32
)
ENGINE = MergeTree
ORDER BY emp_no;

CREATE TABLE dept_emp (
    emp_no           Int32,
    dept_no          String,
    from_date        Date32,
    to_date          Date32
)
ENGINE = MergeTree
ORDER BY (emp_no, dept_no);

CREATE TABLE dept_manager (
    emp_no           Int32,
    dept_no          String,
    from_date        Date32,
    to_date          Date32
)
ENGINE = MergeTree
ORDER BY (emp_no, dept_no);

CREATE TABLE titles (
    emp_no           Int32,
    title            String,
    from_date        Date32,
    to_date          Nullable(Date32)
)
ENGINE = MergeTree
ORDER BY (emp_no, title, from_date);

CREATE TABLE salaries (
    emp_no           Int32,
    salary           Int32,
    from_date        Date32,
    to_date          Date32
)
ENGINE = MergeTree
ORDER BY (emp_no, from_date);

-- xp_sentinel: written only by `tdd domain sentinel-data`, never by create/modify-data.
CREATE TABLE xp_sentinel (
    sentinel_key     String,
    sentinel_ts      DateTime
)
ENGINE = MergeTree
ORDER BY (sentinel_key);
