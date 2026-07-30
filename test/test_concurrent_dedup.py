import sqlite3
from concurrent.futures import ThreadPoolExecutor

from openhouse.idmaintainer import IdMaintainer


def test_processed_id_claim_is_atomic_across_connections(tmp_path):
    database = tmp_path / "processed.db"
    IdMaintainer(str(database)).get_connection()

    def claim():
        return IdMaintainer(str(database)).claim_processed(42)

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: claim(), range(24)))

    assert sum(results) == 1
    with sqlite3.connect(database) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM processed WHERE ID = 42"
        ).fetchone()[0]
    assert count == 1
