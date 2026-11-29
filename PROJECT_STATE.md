# Project State

Updated: 2026-11-29 (America/New_York)
Repository: stoltzie000/nexus-investigation-suite
Default branch: main
Active implementation branch: foundation/dual-program-core
Pilot: GitHub issue #1, Cold Case Database pilot 001 — Tallahassee, September 1957

## User decisions

- Build two separate programs: Cold Case Database and Conspiracy Database.
- Reuse architecture and tooling while keeping their data, indexes, and user workflows isolated.
- The intended audience is global; case research follows the crime location's jurisdiction. Platform operator and data-processing obligations remain separate questions.
- Use public sources, dated monitoring, provenance, neutral inference, and human review.
- GitHub is the code/collaboration home, not the production case database.

## Current state

- The repository initially contained only README, LICENSE, and .gitignore.
- Public issue #1 is a historical-source pilot with a February 20, 2024 cutoff. Leave it unchanged so the challenge is not spoiled.
- Prior assistant research encountered post-cutoff information. That makes the assistant's own run unsuitable as a blind trial. No post-cutoff answer was added to issue #1.
- This branch starts the shared local storage core and command-line interface. The core records dated source metadata, claims, source relationships, and review events in separate SQLite files for each program.
- Local RSS/Atom keyword monitoring is implemented on this branch. It stores matching feed items as reviewable candidate sources, preserves changed item snapshots, suppresses identical repeats, and logs each feed check. It is opt-in local polling, not a hosted daily service or general web search.
- A deterministic candidate-link baseline is implemented on this branch. It compares reviewed, source-linked claims inside the selected program, emits shared-source/text-overlap suggestions, and never changes claims or labels people. It is not a neural model.
- Public contribution workflows, authentication, UI, and production hosting are not implemented.

## Build sequence

1. Establish isolated Cold Case and Conspiracy datasets using a shared storage/provenance core.
2. Add versioned source capture and a source register; keep publication/event/access dates distinct.
3. Extend feed ingestion with versioned source capture, more approved public-source adapters, and a service/scheduler install path.
4. Extend candidate-link analysis beyond lexical overlap with reviewed, source-grounded date/entity relationships and explicit alternatives; never auto-assign guilt, culpability, or person-of-interest status.
5. Add review queues, duplicate/overlap detection, correction history, and jurisdiction-specific configurations.
6. Add a public UI only after authentication, privacy, moderation, retention, and abuse controls are designed.
7. Run the Dorothy Thomas cutoff exercise only with a clean, unexposed reviewer/model and a sealed answer key.

## Current constraints

- Do not publish nonpublic case files, tip contents, private contact details, or unsupported personal allegations.
- Do not merge the Conspiracy Database into the Cold Case Database or share their records.
- Do not claim public tips are redundant with police tips unless an agency has provided a usable, authorized status feed.
- No local repository checkout is available in this workspace; changes are prepared directly on this branch through the GitHub connection.
- Monitoring only polls user-configured HTTPS RSS/Atom feeds; it does not run automatically unless the local process is started.
