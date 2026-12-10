-- =============================================================
-- StarRocks DDL — Employees (HR system: departments, employees,
-- assignments, titles, salary history)
-- Speaks the MySQL protocol (pymysql dialect), but uses the
-- StarRocks Primary Key model: key columns first, no ENGINE /
-- ENUM / FK / secondary KEY, and a DISTRIBUTED BY + replica count.
-- salaries therefore has from_date ahead of salary.
-- =============================================================

CREATE TABLE departments (
    dept_no          VARCHAR(4)      NOT NULL,
    dept_name        VARCHAR(40)     NOT NULL
)
PRIMARY KEY (dept_no)
DISTRIBUTED BY HASH (dept_no) BUCKETS 1
PROPERTIES ("replication_num" = "1");

CREATE TABLE employees (
    emp_no           INT             NOT NULL,
    birth_date       DATE            NOT NULL,
    first_name       VARCHAR(14)     NOT NULL,
    last_name        VARCHAR(16)     NOT NULL,
    gender           CHAR(1)         NOT NULL,
    hire_date        DATE            NOT NULL
)
PRIMARY KEY (emp_no)
DISTRIBUTED BY HASH (emp_no) BUCKETS 1
PROPERTIES ("replication_num" = "1");

CREATE TABLE dept_emp (
    emp_no           INT             NOT NULL,
    dept_no          VARCHAR(4)      NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
)
PRIMARY KEY (emp_no, dept_no)
DISTRIBUTED BY HASH (emp_no, dept_no) BUCKETS 1
PROPERTIES ("replication_num" = "1");

CREATE TABLE dept_manager (
    emp_no           INT             NOT NULL,
    dept_no          VARCHAR(4)      NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE            NOT NULL
)
PRIMARY KEY (emp_no, dept_no)
DISTRIBUTED BY HASH (emp_no, dept_no) BUCKETS 1
PROPERTIES ("replication_num" = "1");

CREATE TABLE titles (
    emp_no           INT             NOT NULL,
    title            VARCHAR(50)     NOT NULL,
    from_date        DATE            NOT NULL,
    to_date          DATE
)
PRIMARY KEY (emp_no, title, from_date)
DISTRIBUTED BY HASH (emp_no, title, from_date) BUCKETS 1
PROPERTIES ("replication_num" = "1");

CREATE TABLE salaries (
    emp_no           INT             NOT NULL,
    from_date        DATE            NOT NULL,
    salary           INT             NOT NULL,
    to_date          DATE            NOT NULL
)
PRIMARY KEY (emp_no, from_date)
DISTRIBUTED BY HASH (emp_no, from_date) BUCKETS 1
PROPERTIES ("replication_num" = "1");

-- xp_sentinel: written only by `tdd domain sentinel-data`, never by create/modify-data.
CREATE TABLE xp_sentinel (
    sentinel_key     VARCHAR(255)    NOT NULL,
    sentinel_ts      DATETIME        NOT NULL
)
PRIMARY KEY (sentinel_key)
DISTRIBUTED BY HASH (sentinel_key) BUCKETS 1
PROPERTIES ("replication_num" = "1");
