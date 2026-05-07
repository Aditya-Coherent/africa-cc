import psycopg2

conn = psycopg2.connect(
    host="coherent-db.cd06u68u6jqz.ap-south-1.rds.amazonaws.com",
    port=5432,
    database="coherent",
    user="postgres",
    password="7rH0PTL6kU9y$PQeDfunWssP",
    sslmode="require",
)
cur = conn.cursor()
cur.execute("SELECT version()")
print(f"Connected: {cur.fetchone()[0][:60]}")
cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
tables = cur.fetchall()
print(f"Tables ({len(tables)}): {[t[0] for t in tables]}")
conn.close()
