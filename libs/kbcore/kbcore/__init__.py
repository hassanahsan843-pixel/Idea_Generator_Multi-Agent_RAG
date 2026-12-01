"""Shared knowledge-base core for M6 (kb), M6i (ingestion) and M7 (analyst).

Owner: Ahsan Khalid. Holds the KB table definitions, the Qdrant REST client and the embedding models,
so the writer (ingestion) and the readers (kb, analyst) can never disagree on the data layout.
"""
