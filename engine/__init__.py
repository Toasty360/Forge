"""Forge v2 engine sidecar.

Thin FastAPI service that owns the on-disk project store, the DAG executor and
node handlers. The kept pipeline (``pipeline/``) and ``engine/meshtools/`` are
called from handlers in ``engine/nodes.py`` and never edited from here.
"""

__version__ = "2.0.0"
