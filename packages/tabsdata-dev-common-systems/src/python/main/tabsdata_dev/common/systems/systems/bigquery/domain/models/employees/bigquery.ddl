-- =============================================================
-- BigQuery DDL — Employees (HR system: departments, employees,
-- assignments, titles, salary history)
-- Runs as one query job per statement, in the domain's dataset.
-- BigQuery enforces no PK/FK constraints and has no indexes or
-- sized strings; a table is filled by a load job.
-- =============================================================

CREATE TABLE departments (
    dept_no          STRING          NOT NULL,
    dept_name        STRING          NOT NULL
);

CREATE TABLE employees (
    emp_no           INT64           NOT NULL,
    birth_date       DATE            NOT NULL,
    first_name       STRING          NOT NULL,
    last_name        STRING          NOT NULL,
    gender           STRING          NOT NULL,
    hire_date        DATE            NOT NULL
);

CREATE TABLE dept_emp (
    emp_no           INT64           NOT NULL,
    dept_no          STRING          NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

CREATE TABLE dept_manager (
    emp_no           INT64           NOT NULL,
    dept_no          STRING          NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

CREATE TABLE titles (
    emp_no           INT64           NOT NULL,
    title            STRING          NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE
);

CREATE TABLE salaries (
    emp_no           INT64           NOT NULL,
    salary           INT64           NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

-- xp_sentinel: written only by `tdd domain sentinel-data`, never by create/modify-data.
CREATE TABLE xp_sentinel (
    sentinel_key     STRING          NOT NULL,
    sentinel_ts      DATETIME        NOT NULL
);
