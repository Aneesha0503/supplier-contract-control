"""Shared reusable infrastructure for independent synthetic enterprise source providers.

Each source system instantiates its own isolated SourceSettings, SourceDatabase,
DeclarativeBase, and FastAPI app — zero shared database credentials or SCC DB access.
"""
