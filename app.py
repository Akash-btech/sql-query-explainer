"""
SQL Query Explainer
-------------------
Paste any SQL query and get a plain-English breakdown: what it does,
clause-by-clause explanation, tables/joins involved, a complexity score,
the logical execution order, and practical optimisation warnings.

Built with Flask + a hand-written SQL analyser (regex/token based,
no external parser dependency). Query history is stored in SQLite.
"""

import os
import re
import sqlite3
from datetime import datetime

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "history.db")

AGGREGATE_FUNCTIONS = ["COUNT", "SUM", "AVG", "MIN", "MAX"]
SCALAR_FUNCTIONS = [
    "UPPER", "LOWER", "LENGTH", "SUBSTR", "TRIM", "ROUND", "COALESCE",
    "NVL", "TO_CHAR", "TO_DATE", "CONCAT", "ABS", "CASE",
]
JOIN_TYPES = [
    "LEFT OUTER JOIN", "RIGHT OUTER JOIN", "FULL OUTER JOIN",
    "LEFT JOIN", "RIGHT JOIN", "FULL JOIN", "INNER JOIN",
    "CROSS JOIN", "JOIN",
]
CLAUSE_KEYWORDS = [
    "SELECT", "FROM", "WHERE", "GROUP BY", "HAVING",
    "ORDER BY", "LIMIT", "OFFSET", "UNION", "INSERT INTO",
    "VALUES", "UPDATE", "SET", "DELETE FROM",
]

SAMPLE_QUERIES = {
    "Employee report (JOIN + GROUP BY)": (
        "SELECT d.department_name, COUNT(e.employee_id) AS total_employees,\n"
        "       ROUND(AVG(e.salary), 2) AS avg_salary\n"
        "FROM employees e\n"
        "INNER JOIN departments d ON e.department_id = d.department_id\n"
        "WHERE e.status = 'ACTIVE'\n"
        "GROUP BY d.department_name\n"
        "HAVING COUNT(e.employee_id) > 5\n"
        "ORDER BY avg_salary DESC\n"
        "LIMIT 10;"
    ),
    "Top customers (subquery)": (
        "SELECT customer_name, total_spent\n"
        "FROM customers c\n"
        "WHERE c.customer_id IN (\n"
        "    SELECT customer_id FROM orders\n"
        "    GROUP BY customer_id\n"
        "    HAVING SUM(amount) > 50000\n"
        ")\n"
        "ORDER BY customer_name;"
    ),
    "Update with condition": (
        "UPDATE products\n"
        "SET price = price * 1.10, updated_at = SYSDATE\n"
        "WHERE category = 'Electronics'\n"
        "  AND stock_quantity > 0;"
    ),
    "Risky query (warnings demo)": (
        "SELECT * FROM orders\n"
        "WHERE UPPER(customer_name) LIKE '%RAJ%'\n"
        "   OR status NOT IN ('DONE', 'CANCELLED');"
    ),
}


# --------------------------------------------------------------------------
# History (SQLite)
# --------------------------------------------------------------------------
def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS history (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   query TEXT NOT NULL,
                   query_type TEXT,
                   complexity INTEGER,
                   created_at TEXT
               )"""
        )


def save_history(query, query_type, complexity):
    try:
        init_db()
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT INTO history (query, query_type, complexity, created_at)"
                " VALUES (?, ?, ?, ?)",
                (query, query_type, complexity,
                 datetime.now().strftime("%Y-%m-%d %H:%M")),
            )
    except sqlite3.Error:
        pass  # history is a nice-to-have, never break the analysis


def load_history(limit=8):
    try:
        init_db()
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute(
                "SELECT query, query_type, complexity, created_at"
                " FROM history ORDER BY id DESC LIMIT ?", (limit,),
            ).fetchall()
        return [
            {"query": r[0], "type": r[1], "complexity": r[2], "at": r[3]}
            for r in rows
        ]
    except sqlite3.Error:
        return []


# --------------------------------------------------------------------------
# SQL analysis
# --------------------------------------------------------------------------
def clean_sql(sql):
    """Remove comments and trailing semicolon, collapse whitespace."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = sql.strip().rstrip(";").strip()
    return re.sub(r"\s+", " ", sql)


def split_clauses(sql):
    """Split a normalised query into {CLAUSE: body} using keyword boundaries."""
    upper = sql.upper()
    hits = []
    for kw in CLAUSE_KEYWORDS:
        for m in re.finditer(r"\b" + re.escape(kw) + r"\b", upper):
            # skip keywords nested inside parentheses (subqueries)
            depth = upper[: m.start()].count("(") - upper[: m.start()].count(")")
            if depth == 0:
                hits.append((m.start(), m.end(), kw))
    hits.sort()
    # keep first occurrence of each clause in order, drop overlaps
    clauses, seen, last_end = {}, set(), -1
    ordered = []
    for start, end, kw in hits:
        if start < last_end or kw in seen:
            continue
        seen.add(kw)
        ordered.append((start, end, kw))
        last_end = end
    for i, (start, end, kw) in enumerate(ordered):
        stop = ordered[i + 1][0] if i + 1 < len(ordered) else len(sql)
        clauses[kw] = sql[end:stop].strip()
    return clauses


def extract_tables(sql, clauses):
    tables = []
    patterns = [
        r"\bFROM\s+([A-Za-z_][\w.]*)",
        r"\bJOIN\s+([A-Za-z_][\w.]*)",
        r"\bINSERT\s+INTO\s+([A-Za-z_][\w.]*)",
        r"\bUPDATE\s+([A-Za-z_][\w.]*)",
        r"\bDELETE\s+FROM\s+([A-Za-z_][\w.]*)",
    ]
    for pat in patterns:
        for name in re.findall(pat, sql, flags=re.I):
            if name.upper() not in ("SELECT",) and name not in tables:
                tables.append(name)
    return tables


def extract_joins(sql):
    joins = []
    upper = sql.upper()
    for jt in JOIN_TYPES:
        for m in re.finditer(r"\b" + jt + r"\s+([A-Za-z_][\w.]*)", upper):
            joins.append({"type": jt.title(), "table": sql[m.start(1):m.end(1)]})
    # de-duplicate (plain JOIN also matches inside LEFT JOIN etc.)
    unique, seen_tables = [], set()
    for j in sorted(joins, key=lambda x: -len(x["type"])):
        if j["table"].lower() not in seen_tables:
            seen_tables.add(j["table"].lower())
            unique.append(j)
    return unique


def analyse(sql_raw):
    sql = clean_sql(sql_raw)
    if not sql:
        return {"error": "Please paste a SQL query first."}
    upper = sql.upper()
    clauses = split_clauses(sql)
    tables = extract_tables(sql, clauses)
    joins = extract_joins(sql)

    if upper.startswith("SELECT") or upper.startswith("WITH"):
        qtype = "SELECT"
    elif upper.startswith("INSERT"):
        qtype = "INSERT"
    elif upper.startswith("UPDATE"):
        qtype = "UPDATE"
    elif upper.startswith("DELETE"):
        qtype = "DELETE"
    else:
        qtype = "OTHER"

    subqueries = len(re.findall(r"\(\s*SELECT\b", upper))
    aggregates = [f for f in AGGREGATE_FUNCTIONS
                  if re.search(r"\b" + f + r"\s*\(", upper)]
    functions = [f for f in SCALAR_FUNCTIONS
                 if re.search(r"\b" + f + r"\b", upper)]
    conditions = []
    if "WHERE" in clauses:
        conditions = [c.strip() for c in
                      re.split(r"\bAND\b|\bOR\b", clauses["WHERE"], flags=re.I)
                      if c.strip()]

    columns = []
    if "SELECT" in clauses:
        columns = [c.strip() for c in clauses["SELECT"].split(",") if c.strip()]

    # ---- plain-English summary -------------------------------------------
    summary_parts = []
    if qtype == "SELECT":
        col_text = ("all columns (*)" if columns == ["*"]
                    else f"{len(columns)} column(s)/expression(s)")
        summary_parts.append(
            f"This query reads {col_text} from "
            f"{', '.join(tables) if tables else 'the source table'}.")
        if joins:
            summary_parts.append(
                f"It joins {len(joins)} table(s): " +
                ", ".join(f"{j['table']} ({j['type']})" for j in joins) + ".")
        if conditions:
            summary_parts.append(
                f"Only rows matching {len(conditions)} filter condition(s) "
                "are kept.")
        if aggregates:
            summary_parts.append(
                "It calculates aggregate values using " +
                ", ".join(aggregates) + ".")
        if "GROUP BY" in clauses:
            summary_parts.append(
                f"Rows are grouped by {clauses['GROUP BY']}, so one row is "
                "returned per group.")
        if "HAVING" in clauses:
            summary_parts.append(
                "Groups are then filtered with HAVING (a filter applied "
                "after grouping).")
        if "ORDER BY" in clauses:
            summary_parts.append(f"Results are sorted by {clauses['ORDER BY']}.")
        if "LIMIT" in clauses:
            summary_parts.append(
                f"Only the first {clauses['LIMIT']} row(s) are returned.")
    elif qtype == "INSERT":
        summary_parts.append(
            f"This query inserts new row(s) into "
            f"{tables[0] if tables else 'the target table'}.")
    elif qtype == "UPDATE":
        summary_parts.append(
            f"This query updates rows in "
            f"{tables[0] if tables else 'the target table'}"
            + (f", changing: {clauses.get('SET', '')}." if "SET" in clauses else "."))
        summary_parts.append(
            f"{len(conditions)} condition(s) decide which rows change."
            if conditions else
            "⚠️ There is no WHERE clause, so EVERY row will be updated.")
    elif qtype == "DELETE":
        summary_parts.append(
            f"This query deletes rows from "
            f"{tables[0] if tables else 'the target table'}.")
        summary_parts.append(
            f"{len(conditions)} condition(s) decide which rows are deleted."
            if conditions else
            "⚠️ There is no WHERE clause, so EVERY row will be deleted.")
    else:
        summary_parts.append("This is not a standard SELECT/INSERT/UPDATE/DELETE "
                             "statement, so only basic structure is shown.")

    # ---- clause-by-clause explanation ------------------------------------
    clause_notes = {
        "SELECT": "Chooses which columns/expressions appear in the result.",
        "FROM": "Names the main table the data comes from.",
        "WHERE": "Filters individual rows before any grouping happens.",
        "GROUP BY": "Combines rows with the same value(s) into one group.",
        "HAVING": "Filters groups after aggregation (like WHERE, but for groups).",
        "ORDER BY": "Sorts the final result set.",
        "LIMIT": "Caps how many rows are returned.",
        "OFFSET": "Skips rows before returning results (pagination).",
        "UNION": "Combines the results of two SELECT statements.",
        "INSERT INTO": "Target table (and optionally columns) for new rows.",
        "VALUES": "The actual values being inserted.",
        "UPDATE": "Table whose existing rows will be changed.",
        "SET": "Column assignments applied to matching rows.",
        "DELETE FROM": "Table rows will be removed from.",
    }
    clause_breakdown = [
        {"clause": kw, "body": body, "note": clause_notes.get(kw, "")}
        for kw, body in clauses.items()
    ]

    # ---- logical execution order ------------------------------------------
    order_map = ["FROM", "WHERE", "GROUP BY", "HAVING", "SELECT",
                 "ORDER BY", "LIMIT"]
    execution_order = [c for c in order_map if c in clauses]
    if joins:
        execution_order.insert(1 if execution_order else 0, "JOIN … ON")

    # ---- complexity score (0-100) -----------------------------------------
    score = 10
    score += len(joins) * 12
    score += subqueries * 18
    score += len(conditions) * 4
    score += len(aggregates) * 6
    score += 10 if "GROUP BY" in clauses else 0
    score += 6 if "HAVING" in clauses else 0
    score += 8 if "UNION" in clauses else 0
    score += 8 if "CASE" in functions else 0
    score = min(score, 100)
    level = ("Beginner" if score < 30 else
             "Intermediate" if score < 60 else "Advanced")

    # ---- optimisation / safety warnings -----------------------------------
    warnings = []
    if columns == ["*"]:
        warnings.append("SELECT * fetches every column — name only the columns "
                        "you need for faster, safer queries.")
    if qtype in ("UPDATE", "DELETE") and "WHERE" not in clauses:
        warnings.append(f"{qtype} without WHERE affects every row in the table. "
                        "Double-check before running.")
    if re.search(r"LIKE\s+'%", upper):
        warnings.append("LIKE with a leading % cannot use a normal index — "
                        "expect a full table scan.")
    if re.search(r"\bNOT\s+IN\b", upper):
        warnings.append("NOT IN can behave unexpectedly with NULL values — "
                        "consider NOT EXISTS instead.")
    if re.search(r"\b(OR)\b", clauses.get("WHERE", "").upper()):
        warnings.append("OR conditions can prevent index usage; sometimes "
                        "UNION of two indexed queries is faster.")
    if re.search(r"\b(UPPER|LOWER|TRIM|TO_CHAR)\s*\(\s*[A-Za-z_]", upper):
        warnings.append("Wrapping a column in a function (e.g. UPPER(col)) "
                        "usually stops the database using its index.")
    if joins and " ON " not in upper:
        warnings.append("A JOIN without an ON condition creates a Cartesian "
                        "product — every row paired with every row.")
    if qtype == "SELECT" and "LIMIT" not in clauses and "WHERE" not in clauses:
        warnings.append("No WHERE and no LIMIT — this may return the whole table.")
    if "DISTINCT" in upper:
        warnings.append("DISTINCT forces a sort/hash to remove duplicates — "
                        "check whether the duplicates come from a JOIN instead.")
    if not warnings:
        warnings.append("No common anti-patterns detected. Still check the "
                        "execution plan (EXPLAIN) on real data volumes.")

    return {
        "query_type": qtype,
        "summary": " ".join(summary_parts),
        "tables": tables,
        "joins": joins,
        "columns": columns,
        "conditions": conditions,
        "aggregates": aggregates,
        "functions": functions,
        "subqueries": subqueries,
        "clauses": clause_breakdown,
        "execution_order": execution_order,
        "complexity": score,
        "level": level,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html", samples=SAMPLE_QUERIES,
                           history=load_history())


@app.route("/api/explain", methods=["POST"])
def api_explain():
    data = request.get_json(silent=True) or {}
    sql = (data.get("sql") or "").strip()
    result = analyse(sql)
    if "error" not in result:
        save_history(sql, result["query_type"], result["complexity"])
        result["history"] = load_history()
    return jsonify(result)


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
