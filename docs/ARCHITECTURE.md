# Architecture

## Products

### Cold Case Database

Case-oriented public research: incident records, jurisdiction, sources, dated claims, reported investigative actions/results where publicly documented, community research tasks, and review history. An internal law-enforcement lead or tip database is not presumed to be available. Redundancy checks can only compare against submissions or lead records the platform is authorized to access.

### Conspiracy Database

A separate research product for evaluating claims about alleged coordinated or concealed activity. It uses the same source/provenance/review components but has its own database file, indexes, application identity, and moderation rules. A shared engine does not imply shared records.

## Shared foundation

The first implementation stores:

- Records with type, description, jurisdiction, and incident date.
- Sources with title, publisher, URL, publication date, access date, and optional archive/hash metadata.
- Claims linked to one or more sources.
- Claim/source relationships: supports, contradicts, or contextualizes.
- Append-only review events for later auditability.

Each application opens a different SQLite file. The database stores an application identity and refuses to open data under the wrong program key. The default files live outside the Git checkout in the user's home directory.

## Local feed monitoring

The CLI polls explicitly configured HTTPS RSS/Atom feeds. Each feed belongs to one program database and has its own keyword list. The monitor limits downloads to 2 MiB, uses a 20-second timeout, blocks non-public IP destinations and non-HTTPS redirects, and stores matching feed items as unreviewed candidates. Identical item snapshots are suppressed per feed; changed snapshots are retained as new versions, and each check is logged. The default mode checks once; a local user can run a 24-hour polling loop.

This is not general web search and it does not crawl linked pages. Search-engine adapters, source-specific access terms, service installation, and hosted scheduling remain future work. Feed matches require human review and do not become claims automatically.

## Candidate-link analysis

The current deterministic baseline compares only human-reviewed claims with cited sources, and only within the selected program database. It proposes links for an identical source citation or a configurable number of shared terms. Every result is stored with its source/term basis and algorithm version, then remains pending until explicitly accepted or rejected with reviewer rationale. Reviewing a candidate does not change either claim's status. It does not assign people, suspects, guilt, motive, or coordination, and it does not publish results. This is a transparent overlap heuristic, not a neural model; a later model adapter must use the same provenance and review contract.

## Future monitoring and inference

Planned pipeline:

1. A program-specific watchlist defines keywords, jurisdictions, source domains, languages, and permitted access methods.
2. A scheduler checks approved public sources and records query time, source date, result URL, and capture hash.
3. Deduplication groups repeated URLs and near-identical documents while preserving every distinct publication and date.
4. Extraction proposes dated claims and candidate links with exact supporting passages.
5. Human reviewers accept, reject, qualify, or mark a proposal unresolved. The system records the decision and rationale.
6. Public pages publish only reviewed material and expose provenance, corrections, and uncertainty.

Inference must distinguish source text, extracted claims, and system-generated hypotheses. It must not convert a connection into an accusation or a suspect/person-of-interest label. It must show alternative explanations and missing evidence. No automated inference is a finding of guilt or proof of a conspiracy.

## Jurisdiction

A cold-case record identifies the location where the incident occurred and the relevant local jurisdiction. The platform also needs a separate compliance map for its own operator, hosting, users, and data processing. A case-location field alone does not settle the platform's legal obligations.

## Deployment boundary

This repository is public. It contains code and documentation only. Case records, tip content, credentials, private source captures, and personal contact data must not be committed here. The current CLI is local-only. A multi-user global service needs authentication, authorization, encryption, abuse reporting, moderation, retention/deletion controls, and a jurisdiction-aware review before deployment.
