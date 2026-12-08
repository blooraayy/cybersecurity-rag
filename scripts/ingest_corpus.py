import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.ingestion import ingest


if __name__ == "__main__":
    ingest()
