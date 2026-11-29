# Nexus Investigation Suite

A shared research engine for two separate public-interest programs:

1. Cold Case Database
2. Conspiracy Database

The programs share source citations, dated claims, evidence links, review history, and future monitoring/inference components. Their records and databases remain separate.

## Current build

Foundation release: local SQLite stores, source-linked claims, and local RSS/Atom keyword monitoring. Python 3.11+; no runtime third-party dependencies.

This is an early local prototype. It does not crawl the web, run daily searches, infer suspects, accept public submissions, send tips to law enforcement, or provide authentication or a hosted service. Do not expose it to the internet or put sensitive case material in this public repository.

## Start

Install from the repository root:

    python -m pip install -e .

Initialize the two independent local databases:

    nexus init cold-case
    nexus init conspiracy

Add an HTTPS RSS/Atom feed to one program and check it once:

    nexus add-feed cold-case --name "Agency updates" --url "https://example.gov/feed.xml" --keywords "case phrase" "victim name"
    nexus monitor cold-case
    nexus hits cold-case

Keep checking every 24 hours in a local process:

    nexus monitor cold-case --loop --interval-hours 24

Matches enter an unreviewed candidate queue. The monitor does not create claims or conclusions.

After recording and reviewing source-backed claims, request candidate links inside that program only:

    nexus review-claim cold-case --claim-id CLAIM_ID --status accepted --rationale "Checked the cited source"
    nexus suggest-links cold-case
    nexus candidate-links cold-case
    nexus review-link cold-case --candidate-id CANDIDATE_ID --status rejected --rationale "The cited passages concern different events"

Candidate links are stored with their source/term basis and algorithm version. They remain pending until explicitly accepted or rejected; reviewing a link does not change either claim.
See the command list:

    nexus --help

Database files default to the user's home folder under .nexus-investigation-suite and are not stored in this repository.

## Project structure

- src/nexus/store.py — isolated SQLite storage and provenance relationships
- src/nexus/cli.py — local command-line interface
- src/nexus/monitor.py — HTTPS RSS/Atom polling and keyword matching
- src/nexus/analysis.py — conservative, source-grounded candidate-link suggestions
- docs/ARCHITECTURE.md — product and system boundaries
- docs/SAFETY_AND_PROVENANCE.md — source, privacy, and review rules
- PROJECT_STATE.md — current checkpoint and next build steps

## Working principles

A source is not automatically true. A claim is not automatically a fact. Inferences remain labeled as proposals and require human review. Contradictory and exculpatory material is first-class. The cold-case pilot in GitHub issue #1 remains a separate historical-cutoff exercise; this foundation does not add its post-cutoff resolution to the public issue.
