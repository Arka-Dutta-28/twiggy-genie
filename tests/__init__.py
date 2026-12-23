# Makes tests/ a package so `python3 -m unittest` (run from the repo root) finds every test.
# codex's files import each other by bare name (`from mcp_client import ...`), so put this folder
# on the path too; both import styles then work.
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
