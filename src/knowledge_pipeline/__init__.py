"""knowledge_pipeline: ingest AI chats into a canonical archive and extract memory."""

__version__ = "0.2.0"

from knowledge_pipeline.config import HERMES, LUMO, CLINE, TAKEOUT
from knowledge_pipeline.sources.hermes import HermesExporter
from knowledge_pipeline.sources.lumo import LumoExporter
from knowledge_pipeline.sources.cline import ClineExporter
from knowledge_pipeline.sources.takeout import TakeoutExporter

__all__ = [
    "__version__",
    "HERMES", "LUMO", "CLINE", "TAKEOUT",
    "HermesExporter", "LumoExporter", "ClineExporter", "TakeoutExporter",
]
