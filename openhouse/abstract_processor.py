"""Abstract class defining the 'Processor' interface"""
from typing import Dict

from openhouse.logging import logger

class Processor:
    """Processor interface. OpenHouse runs sequences of exposes through
       a set of processors that stack on each other"""

    def process_expose(self, expose: Dict) -> Dict:
        """Mutate the expose. Should be implemented in the subclass"""
        return expose

    def process_exposes(self, exposes):
        """Apply the processor to every expose in the sequence"""
        processor_name = type(self).__name__

        def _safe_process():
            for expose in exposes:
                try:
                    processed = self.process_expose(expose)
                    yield expose if processed is None else processed
                except Exception as exc:
                    logger.warning(
                        "Processor %s failed for expose id=%s title=%r: %s",
                        processor_name,
                        expose.get("id") if isinstance(expose, dict) else None,
                        expose.get("title") if isinstance(expose, dict) else expose,
                        exc,
                        exc_info=True,
                    )
                    yield expose

        return _safe_process()
