import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.connection import init_db, table_counts  # noqa: E402


def main() -> None:
    settings = get_settings()
    init_db(settings)
    counts = table_counts(settings)
    for table, count in counts.items():
        print(f"OK table {table}: {count}")


if __name__ == "__main__":
    main()
