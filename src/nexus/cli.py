"""Local command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from nexus.store import PROGRAMS, Store
from nexus.monitor import FeedMonitor
from nexus.analysis import ALGORITHM_VERSION, suggest_links


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="nexus",
        description="Local-first tools for isolated Cold Case and Conspiracy databases.",
    )
    commands = root.add_subparsers(dest="command", required=True)

    def program_arg(command: argparse.ArgumentParser) -> None:
        command.add_argument("program", choices=sorted(PROGRAMS))
        command.add_argument("--db", help="optional database path; defaults outside this repository")

    init = commands.add_parser("init", help="initialize one program's separate local database")
    program_arg(init)

    record = commands.add_parser("add-record", help="create a record")
    program_arg(record)
    record.add_argument("--title", required=True)
    record.add_argument("--kind", required=True)
    record.add_argument("--description", default="")
    record.add_argument("--jurisdiction", default="")
    record.add_argument("--incident-date")

    source = commands.add_parser("add-source", help="register a source")
    program_arg(source)
    source.add_argument("--title", required=True)
    source.add_argument("--url", required=True)
    source.add_argument("--publisher", default="")
    source.add_argument("--publication-date")
    source.add_argument("--event-date")
    source.add_argument("--archive-url", default="")
    source.add_argument("--sha256", default="")
    source.add_argument("--notes", default="")

    claim = commands.add_parser("add-claim", help="record a sourced or proposed claim")
    program_arg(claim)
    claim.add_argument("--record-id", required=True)
    claim.add_argument("--statement", required=True)
    claim.add_argument("--claim-type", required=True)

    link = commands.add_parser("link-source", help="link a claim to a source")
    program_arg(link)
    link.add_argument("--claim-id", required=True)
    link.add_argument("--source-id", required=True)
    link.add_argument("--relation", required=True)
    link.add_argument("--passage", default="")

    show = commands.add_parser("show", help="show a record, claims, sources, and review history")
    program_arg(show)
    show.add_argument("--record-id", required=True)

    feed = commands.add_parser("add-feed", help="add an HTTPS RSS/Atom feed to one program")
    program_arg(feed)
    feed.add_argument("--name", required=True)
    feed.add_argument("--url", required=True)
    feed.add_argument("--keywords", nargs="+", required=True)

    feeds = commands.add_parser("feeds", help="list this program's configured feeds")
    program_arg(feeds)

    monitor = commands.add_parser("monitor", help="check configured feeds once or at an interval")
    program_arg(monitor)
    monitor.add_argument("--loop", action="store_true")
    monitor.add_argument("--interval-hours", type=float, default=24)

    hits = commands.add_parser("hits", help="list matched feed items")
    program_arg(hits)
    hits.add_argument("--status", choices=("new","reviewed","dismissed"))
    hits.add_argument("--limit", type=int, default=50)

    review = commands.add_parser("review-hit", help="review or dismiss a feed match")
    program_arg(review)
    review.add_argument("--hit-id", required=True)
    review.add_argument("--status", choices=("reviewed","dismissed"), required=True)
    review.add_argument("--rationale", default="")

    review_claim = commands.add_parser("review-claim", help="review a claim after checking its sources")
    program_arg(review_claim)
    review_claim.add_argument("--claim-id", required=True)
    review_claim.add_argument("--status", choices=("accepted","contested","rejected","withdrawn"), required=True)
    review_claim.add_argument("--rationale", required=True)

    suggest = commands.add_parser("suggest-links", help="find source-grounded candidate links")
    program_arg(suggest)
    suggest.add_argument("--min-shared-terms", type=int, default=3)
    suggest.add_argument("--limit", type=int, default=100)

    candidate_links = commands.add_parser(
        "candidate-links", help="list persisted candidate links"
    )
    program_arg(candidate_links)
    candidate_links.add_argument(
        "--status", choices=("pending", "accepted", "rejected")
    )
    candidate_links.add_argument("--limit", type=int, default=100)

    review_link = commands.add_parser(
        "review-link", help="accept or reject a candidate link"
    )
    program_arg(review_link)
    review_link.add_argument("--candidate-id", required=True)
    review_link.add_argument(
        "--status", choices=("accepted", "rejected"), required=True
    )
    review_link.add_argument("--rationale", required=True)

    return root


def store_for(args: argparse.Namespace) -> Store:
    return Store(args.program, Path(args.db) if args.db else None)


def main() -> None:
    args = parser().parse_args()
    store = store_for(args)
    try:
        if args.command == "init":
            store.initialize()
            result = {"program": args.program, "database": str(store.path), "initialized": True}
        elif args.command == "add-record":
            result = {"record_id": store.add_record(
                args.title, args.kind, args.description, args.jurisdiction, args.incident_date
            )}
        elif args.command == "add-source":
            result = {"source_id": store.add_source(
                args.title, args.url, args.publisher, args.publication_date, args.event_date,
                args.archive_url, args.sha256, args.notes
            )}
        elif args.command == "add-claim":
            result = {"claim_id": store.add_claim(
                args.record_id, args.statement, args.claim_type
            )}
        elif args.command == "link-source":
            store.link_source(args.claim_id, args.source_id, args.relation, args.passage)
            result = {"linked": True, "claim_id": args.claim_id, "source_id": args.source_id}
        elif args.command == "add-feed":
            result = {"feed_id": store.add_feed(args.name,args.url,args.keywords)}
        elif args.command == "feeds":
            result = store.list_feeds()
        elif args.command == "monitor":
            watcher = FeedMonitor(store)
            if args.loop:
                for result in watcher.run_forever(args.interval_hours):
                    print(json.dumps(result,indent=2,ensure_ascii=False),flush=True)
                return
            result = watcher.run_once()
        elif args.command == "hits":
            result = store.list_monitor_hits(args.limit,args.status)
        elif args.command == "review-hit":
            store.review_monitor_hit(args.hit_id,args.status,args.rationale)
            result = {"reviewed":args.hit_id,"status":args.status}
        elif args.command == "review-claim":
            store.review_claim(args.claim_id,args.status,args.rationale)
            result = {"reviewed":args.claim_id,"status":args.status}
        elif args.command == "suggest-links":
            suggestions = suggest_links(
                store.inference_corpus(), args.min_shared_terms, args.limit
            )
            result = store.save_candidate_links(
                suggestions, ALGORITHM_VERSION
            )
        elif args.command == "candidate-links":
            result = store.list_candidate_links(args.limit, args.status)
        elif args.command == "review-link":
            store.review_candidate_link(
                args.candidate_id, args.status, args.rationale
            )
            result = {
                "reviewed": args.candidate_id,
                "status": args.status,
            }
        else:
            result = store.show_record(args.record_id)
        print(json.dumps(result,indent=2,ensure_ascii=False))
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        raise SystemExit(2) from error
