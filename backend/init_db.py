"""One-shot: create the database and a login that can reach only that database. Safe to re-run."""
import os
import time

import pyodbc

name, user = os.environ.get("DB_NAME", "assets"), os.environ.get("DB_USER", "asset_app")
if not all(x.replace("_", "").isalnum() for x in (name, user)):
    raise SystemExit("DB_NAME and DB_USER may only contain letters, digits and underscores")
password = os.environ["DB_PASSWORD"].replace("'", "''")


def connect(database):
    value = os.environ["SA_PASSWORD"].replace("}", "}}")
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={os.environ.get('DB_HOST', 'db')},1433;DATABASE={database};"
        f"UID=sa;PWD={{{value}}};Encrypt=yes;TrustServerCertificate=yes", autocommit=True, timeout=10)


for attempt in range(30):
    try:
        master = connect("master")
        break
    except pyodbc.Error as exc:
        if attempt == 29:
            raise
        print("Waiting for SQL Server:", exc.args[0], flush=True)
        time.sleep(3)

master.execute(f"IF DB_ID('{name}') IS NULL CREATE DATABASE [{name}]")
# Readers don't block writers, so a long sync won't freeze the app.
master.execute(f"IF (SELECT is_read_committed_snapshot_on FROM sys.databases WHERE name='{name}') = 0 "
               f"ALTER DATABASE [{name}] SET READ_COMMITTED_SNAPSHOT ON WITH ROLLBACK IMMEDIATE")
master.execute(f"IF SUSER_ID('{user}') IS NULL CREATE LOGIN [{user}] WITH PASSWORD = '{password}' "
               f"ELSE ALTER LOGIN [{user}] WITH PASSWORD = '{password}'")
app = connect(name)
app.execute(f"IF USER_ID('{user}') IS NULL CREATE USER [{user}] FOR LOGIN [{user}]")
app.execute(f"ALTER ROLE db_owner ADD MEMBER [{user}]")
print("Database ready")
