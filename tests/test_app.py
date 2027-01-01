import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import analyse, app  # noqa: E402


def test_select_join_groupby():
    r = analyse(
        "SELECT d.name, COUNT(e.id) FROM employees e "
        "INNER JOIN departments d ON e.dept_id = d.id "
        "WHERE e.status='ACTIVE' GROUP BY d.name HAVING COUNT(e.id)>5 "
        "ORDER BY d.name LIMIT 10"
    )
    assert r["query_type"] == "SELECT"
    assert set(r["tables"]) == {"employees", "departments"}
    assert r["joins"][0]["type"] == "Inner Join"
    assert "COUNT" in r["aggregates"]
    assert r["execution_order"][0] == "FROM"
    assert r["complexity"] >= 40
    assert r["level"] == "Intermediate"


def test_subquery_detected():
    r = analyse("SELECT * FROM customers WHERE id IN (SELECT customer_id FROM orders)")
    assert r["subqueries"] == 1
    assert any("SELECT *" in w for w in r["warnings"])


def test_update_without_where_warns():
    r = analyse("UPDATE products SET price = price * 1.1")
    assert r["query_type"] == "UPDATE"
    assert any("every row" in w for w in r["warnings"])


def test_risky_patterns():
    r = analyse("SELECT * FROM orders WHERE UPPER(name) LIKE '%RAJ%' OR status NOT IN ('DONE')")
    joined = " ".join(r["warnings"])
    assert "leading %" in joined and "NOT IN" in joined


def test_empty_query():
    assert "error" in analyse("   ")


def test_api_and_pages():
    client = app.test_client()
    assert client.get("/health").json == {"status": "ok"}
    assert client.get("/").status_code == 200
    resp = client.post("/api/explain", json={"sql": "SELECT id FROM users WHERE age > 18"})
    assert resp.status_code == 200
    assert resp.json["query_type"] == "SELECT"
    assert resp.json["tables"] == ["users"]
