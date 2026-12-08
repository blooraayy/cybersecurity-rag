import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.evaluation import validate_golden_set


if __name__ == "__main__":
    print(json.dumps(validate_golden_set(), indent=2, ensure_ascii=False))
