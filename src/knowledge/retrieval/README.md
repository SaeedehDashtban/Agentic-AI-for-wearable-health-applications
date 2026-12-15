# Retrieval

`search.py`: vector search over one shared collection, excluding expired documents (judged on a given date) and refusing `patient_history__*` (use `HistoryRetriever`).
