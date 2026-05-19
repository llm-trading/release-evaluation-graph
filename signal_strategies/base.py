from __future__ import annotations
from abc import ABC, abstractmethod


class BaseSignalStrategy(ABC):
    """Contract for all signal processing strategies.

    A strategy encapsulates the logic that transforms a single article dict
    into a signal record. It is a plain Python collaborator injected into
    run_signals_node at graph compile time.

    To add a new strategy:
    1. Create signal_strategies/<name>/ with strategy.py + STRATEGY.md
    2. Implement BaseSignalStrategy.process_article()
    3. Register in signal_strategies/__init__.py
    4. Set SIGNAL_STRATEGY = "<name>" in CONFIG.py
    """

    @abstractmethod
    def process_article(self, article: dict) -> dict | None:
        """Process one article and return a signal record, or None to skip.

        Parameters
        ----------
        article : dict
            Full article dict: {title, published_date, source, link, body}

        Returns
        -------
        dict
            {"link": str, "extracted": dict, "enriched": dict,
             "signal": dict, "evaluation": None}
        None
            Skip this article (no ticker found, unrecoverable error).
            The caller is responsible for calling mark_skipped(link).
        """

    def name(self) -> str:
        return self.__class__.__name__
