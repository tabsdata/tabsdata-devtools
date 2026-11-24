#
# Copyright 2026 Tabsdata Inc.
#

# llamacpp system: a local LLM served by llama.cpp's llama-server. Every verb
# runs the shared command in _common/commands.

from tabsdata_dev.common.systems.systems.llamacpp.backend import Llamacpp

__all__ = ["Llamacpp"]
