# 🔍 SQL Query Explainer

Paste any SQL query and instantly understand it — in plain English.

Built by **Akash Ramesh** (2026 B.Tech, Artificial Intelligence & Data Science)
with **Python + Flask** and a hand-written SQL analyser.

## ✨ Features

- **Plain-English summary** — what the query actually does, in simple words
- **Clause-by-clause breakdown** — SELECT / FROM / WHERE / GROUP BY / HAVING /
  ORDER BY / LIMIT, each explained next to your own code
- **Tables & joins detection** — every table involved and the join types used
- **Complexity score (0–100)** — Beginner / Intermediate / Advanced, based on
  joins, subqueries, aggregates, grouping and conditions
- **Logical execution order** — shows that SQL runs FROM → WHERE → GROUP BY →
  HAVING → SELECT → ORDER BY → LIMIT, not in written order
- **Optimisation & safety warnings** — catches `SELECT *`, `UPDATE`/`DELETE`
  without `WHERE`, leading-`%` LIKE, `NOT IN` NULL traps, functions wrapping
  indexed columns, JOINs without `ON` (Cartesian product), and more
- **Subquery, aggregate & function detection** — COUNT/SUM/AVG, UPPER/NVL/
  TO_CHAR/CASE, nested SELECTs
- **Sample queries** — one click to try JOIN + GROUP BY, subquery, UPDATE and
  a deliberately risky query
- **Query history** — recent explanations saved in SQLite
- **JSON API** — `POST /api/explain` with `{"sql": "..."}`

## 🛠️ Tech stack

| Layer    | Technology                          |
|----------|-------------------------------------|
| Backend  | Python, Flask                       |
| Analysis | Custom regex/token SQL analyser     |
| Database | SQLite (query history)              |
| Frontend | HTML, CSS, vanilla JavaScript       |
| Tests    | pytest                              |

## ▶️ Run it locally

```bash
git clone https://github.com/Akash-btech/sql-query-explainer.git
cd sql-query-explainer
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 and paste a query — or click a sample.

## 🧪 Run tests

```bash
pip install pytest
pytest tests/ -v
```

## 💡 Why I built this

While learning SQL, PL/SQL and Oracle Database, I noticed beginners can write
queries but struggle to *read* and *debug* them. This tool breaks any query
into understandable pieces and flags the mistakes that make queries slow or
dangerous — the same checks I now apply to my own SQL.

## 🔭 Future ideas

- Visual join diagram between tables
- Oracle PL/SQL block explanation (procedures, triggers)
- Index suggestions based on WHERE/JOIN columns
