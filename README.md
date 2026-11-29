# Nexus Investigation Suite

A shared research engine for two separate public-interest programs:

1. Cold Case Database
2. Conspiracy Database

The programs share source citations, dated claims, evidence links, review history, and future monitoring/inference components. Their records and databases remain separate.

## Current build

Foundation release: local SQLite stores and a command-line interface for creating records, preserving source metadata, recording claims, and linking each claim to sources that support, contradict, or contextualize it. Python 3.11+; standard library only.

This is an early local prototype. It does not crawl the web, run daily searches, infer suspects, accept public submissions, send tips to law enforcement, or provide authentication or a hosted service. Do not expose it to the internet or put sensitive case material in this public repository.

## Start

Install from the repository root:

    python -m pip install -e .

Initialize the two independent local databases:

    nexus init cold-case
    nexus init conspiracy

See the command list:

    nexus --help

Database files default to the user's home folder under .nexus-investigation-suite and are not stored in this repository.

## Project structure

- src/nexus/store.py — isolated SQLite storage and provenance relationships
- src/nexus/cli.py — local command-line interface
- docs/ARCHITECTURE.md — product and system boundaries
- docs/SAFETY_AND_PROVENANCE.md — source, privacy, and review rules
- PROJECT_STATE.md — current checkpoint and next build steps

## Working principles

A source is not automatically true. A claim is not automatically a fact. Inferences remain labeled as proposals and require human review. Contradictory and exculpatory material is first-class. The cold-case pilot in GitHub issue #1 remains a separate historical-cutoff exercise; this foundation does not add its post-cutoff resolution to the public issue.
