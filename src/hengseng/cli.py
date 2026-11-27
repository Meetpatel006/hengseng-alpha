"""Command-line entry point for the HengSeng Sentiment Agent."""

from __future__ import annotations

import argparse
import sys
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="hengseng-run",
        description="HengSeng Sentiment Alpha - CLI runner",
    )
    parser.add_argument(
        "--mode",
        choices=["ingest", "analyze", "full", "serve"],
        default="full",
        help="Pipeline mode: ingest, analyze, full, or serve (default: full)",
    )
    parser.add_argument(
        "--tickers",
        nargs="*",
        default=None,
        metavar="TICKER",
        help="Specific tickers to process (default: all)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=10,
        help="Lookback days for ingestion (default: 10)",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Host to bind the API server (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for the API server (default: 8000)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="Max ingestion workers (default: 3)",
    )

    args = parser.parse_args()

    if args.mode == "serve":
        try:
            import uvicorn
        except ImportError:
            print("uvicorn is required for serve mode.", file=sys.stderr)
            sys.exit(1)
        uvicorn.run(
            "hengseng.api.app:app",
            host=args.host,
            port=args.port,
            reload=False,
        )
        return

    from hengseng.db import Database

    db = Database()
    db.init_db()
    run_id = db.start_pipeline_run(args.mode)
    details: dict[str, Any] = {}

    try:
        if args.mode in ("full", "ingest"):
            from hengseng.ingestion.orchestrator import ingest_all

            print(
                f"[ingest] Starting ingestion - tickers={args.tickers}, days={args.days}, workers={args.workers}"
            )
            ingest_res = ingest_all(
                db=db, tickers=args.tickers, days=args.days, max_workers=args.workers
            )
            details["ingest"] = ingest_res
            print(f"[ingest] Done: {ingest_res}")

        if args.mode in ("full", "analyze"):
            from hengseng.analytics.pipeline import analyze_all

            print(f"[analyze] Starting analytics - tickers={args.tickers}")
            analyze_res = analyze_all(db=db, tickers=args.tickers)
            details["analyze"] = analyze_res
            print(f"[analyze] Done: {analyze_res}")

        db.finish_pipeline_run(run_id, "completed", details)
    except Exception as exc:
        db.finish_pipeline_run(run_id, "failed", {"error": str(exc), **details})
        raise


if __name__ == "__main__":
    main()
