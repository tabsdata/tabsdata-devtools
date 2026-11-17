#
# Copyright 2026 Tabsdata Inc.
#

"""Run by the venv's own python: its sys.path as JSON, which `tdd ide` writes
as the interpreter's class path (stdlib, lib-dynload, site-packages and every
editable install's source directory)."""

import json
import sys

print(json.dumps(sys.path))
