#
# Copyright 2026 Tabsdata Inc.
#

"""twine -- `tdd twine ARGS` is twine itself, from the twine toolset.

The tool's entry point is twine's own (``twine.__main__:main``), so nothing
here runs: this module only names what the package is for. Credentials are twine's
own ``-u``/``-p`` (or TWINE_USERNAME/TWINE_PASSWORD): ``tdd env set
--pypi-uv-publish`` exports UV_PUBLISH_USERNAME/UV_PUBLISH_PASSWORD, uv publish's
names, for ``-u``/``-p`` to pass on.
"""

#: What `[project.scripts]` points `twine` at -- twine's own entry point; a
#: test holds the two in step.
ENTRY_POINT = "twine.__main__:main"
