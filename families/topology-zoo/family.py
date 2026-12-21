"""The Internet Topology Zoo graphs: the same queries and formats as the Gridkit power grids (see
`families/gridkit/family.py`): a source and one or more targets, of value the probability that the
source does not reach every target."""

from bench import families

_gridkit = families.module("gridkit")

VERSION = 1
FORMATS = _gridkit.FORMATS
QUERY_KINDS = _gridkit.QUERY_KINDS
kind = _gridkit.kind
