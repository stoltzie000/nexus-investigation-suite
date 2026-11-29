# Safety, privacy, and provenance

## Evidence discipline

- Keep publication date, underlying event/record date, access date, and capture date in separate fields.
- Preserve the source URL and, when lawfully available, an archive reference and SHA-256 digest.
- Every material claim must link to one or more sources and classify each source link as support, contradiction, or context.
- Record who reviewed a claim, when, what changed, and why. Corrections do not erase prior review events.
- Distinguish reported fact, official conclusion, lead, hypothesis, and counterevidence.
- Avoid numerical confidence scores unless a validated method and calibration data exist.

## Inference output

The current analyzer compares only reviewed, source-linked claims inside the selected program. Shared words and citations are discovery aids, not corroboration. It does not infer identity, guilt, motive, or coordination. Reviewers must inspect primary sources, contradictory evidence, dates, and alternative explanations before adopting a proposed link.

## People and allegations

- A system-generated connection is a research suggestion, never a determination that a person is involved.
- The system must not assign a person-of-interest, suspect, or culpability status automatically. It may quote a public agency's dated designation with the source and the agency's exact terminology.
- Minimize personal data. Do not collect or publish private addresses, personal phone numbers, credentials, financial account details, precise location history, or unrelated family information.
- Use pseudonymous references for private individuals unless naming is necessary to accurately describe a relevant public record. Require direct sourcing and human review before a name is shown publicly.
- Include exculpatory, contradictory, and alternative-explanation material alongside inculpatory claims.
- Do not encourage contacting, surveilling, confronting, or pressuring people connected to a case.
- Provide a correction, appeal, and removal process before opening public submissions.

## Tips and duplication

The platform cannot see what a law-enforcement agency has received unless the agency provides an authorized interface or publishes a status update. Do not tell users that a lead is redundant with police submissions based on guesswork. The MVP can detect overlap only within platform-held, authorized records. Do not route tips to law enforcement automatically.

## Feed monitoring

The local monitor polls only explicitly configured HTTPS RSS/Atom feeds. It checks that feed hosts resolve to public addresses, rechecks HTTPS redirects, limits response size and time, and stores only matching feed metadata and summaries. Feed content is unverified third-party material. Matches belong in a review queue; they are not facts. Do not use feeds that prohibit this access or reuse.

## Program separation

Cold Case and Conspiracy records must never share a database, search index, embeddings collection, cache, or inference context. Shared software components may be reused. Program identifiers and access checks must be enforced at each storage boundary.

## Public challenge

GitHub issue #1 is a cutoff-based exercise. The assistant's prior exposure to post-cutoff material contaminates its own result. Preserve the issue as written and use a clean reviewer/model plus a sealed answer key for a valid blind run.
