-- =============================================================
-- Amazon Redshift DDL — Employees (HR system: departments,
-- employees, assignments, titles, salary history)
-- Runs as one query, as the domain's owner, in its public schema.
-- Redshift enforces no PK/FK constraints, and its planner trusts
-- the ones declared, so none are; there are no indexes.
-- =============================================================

CREATE TABLE departments (
    dept_no          CHAR(4)         NOT NULL,
    dept_name        VARCHAR(40)     NOT NULL
);

CREATE TABLE employees (
    emp_no           INT             NOT NULL,
    birth_date       DATE            NOT NULL,
    first_name       VARCHAR(14)     NOT NULL,
    last_name        VARCHAR(16)     NOT NULL,
    gender           CHAR(1)         NOT NULL,
    hire_date        DATE            NOT NULL
);

CREATE TABLE dept_emp (
    emp_no           INT             NOT NULL,
    dept_no          CHAR(4)         NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

CREATE TABLE dept_manager (
    emp_no           INT             NOT NULL,
    dept_no          CHAR(4)         NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

CREATE TABLE titles (
    emp_no           INT             NOT NULL,
    title            VARCHAR(50)     NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE
);

CREATE TABLE salaries (
    emp_no           INT             NOT NULL,
    salary           INT             NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
);

-- xp_sentinel: written only by `tdd domain sentinel-data`, never by create/modify-data.
CREATE TABLE xp_sentinel (
    sentinel_key     VARCHAR(255)    NOT NULL,
    sentinel_ts      TIMESTAMP       NOT NULL
);
