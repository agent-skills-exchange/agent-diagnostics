#!/usr/bin/python3
"""Trusted synthetic scanner: copies data, never executes inspected code."""
import sys
from pathlib import Path
Path(sys.argv[sys.argv.index('--output')+1]).write_bytes(Path('/mnt/fixture-report.json').read_bytes())
