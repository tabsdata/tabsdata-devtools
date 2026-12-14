#Requires -Version 7.0
#
# Copyright 2026 Tabsdata Inc.
#
# `tdd xp --post-conn aks`: run after each connection xp creates, for an AKS cluster.
# The twin of aks.sh, which xp runs under a POSIX shell.
#
# Reads one JSON document on stdin -- project, project_id, collection,
# collection_id, connection_id and connection, the connection as xp sent it,
# secrets included -- and does nothing with it yet: the place to configure what
# the connection needs from an AKS cluster's network.

# The document; left unread, xp's write could block.
$null = [Console]::OpenStandardInput().CopyTo([System.IO.Stream]::Null)
exit 0
