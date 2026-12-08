import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.db import install_schema


if __name__ == "__main__":
    install_schema()
    print("Installed schema cybersecurity_rag in the configured PostgreSQL database.")
