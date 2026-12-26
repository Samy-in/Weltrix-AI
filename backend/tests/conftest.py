"""Pytest setup: put ``backend/`` on sys.path and keep the legacy
standalone suite (test_backend.py) out of pytest collection — it is a
script with module-level ``sys.exit`` and runs via CI as its own step."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

collect_ignore = ["test_backend.py"]
