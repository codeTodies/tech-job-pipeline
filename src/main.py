import argparse
import uuid

from src import database, load_raw, transform


def cleanup_orphaned_runs(conn, timeout_minutes: int =60) -> int:
    if timeout_minutes <= 0:
        raise ValueError(f"Timeout minutes cannot be negative or Zero: {timeout_minutes}")
    with conn.cursor() as cur:
        cur.execute("""UPDATE pipeline_runs
                        SET status = 'FAILED',
                        end_time = NOW(),
                        error_summary = COALESCE(error_summary, 'Marked FAILED by orphan cleanup after exceeding timeout')
                        WHERE status = 'RUNNING' AND start_time < NOW() - make_interval(mins => %s)
""", (timeout_minutes,))
        updated = cur.rowcount
    conn.commit()
    return updated

def run_pipeline(conn, 
                 mode: str = "FULL", 
                 query: str = "data engineer", 
                 num_pages: int = 1, 
                 reprocess_run_id: str | None = None , 
                 orphan_timeout_minutes: int = 60,) -> dict:
    orphan_cleaned = cleanup_orphaned_runs(conn, orphan_timeout_minutes)
    if mode == "FULL":
        extraction_run_id = load_raw.run_raw_load(conn, query=query, num_pages=num_pages)
        transform_run_id = transform.run_transform(conn, extraction_run_id)
    elif mode == "EXTRACT_ONLY":
        extraction_run_id = load_raw.run_raw_load(conn, query=query, num_pages=num_pages)
        transform_run_id = None
    elif mode == "TRANSFORM_ONLY":
        if not reprocess_run_id:
            raise ValueError('Do not have reprocess run id for transform')
        else:
            extraction_run_id = reprocess_run_id
            transform_run_id = transform.run_transform(conn, extraction_run_id)
    else:
        raise ValueError(f"Unsupported mode: {mode}")
    return {"mode": mode, 
            "orphan_cleaned": orphan_cleaned,
            "extraction_run_id": extraction_run_id,
            "transform_run_id":transform_run_id}

def parse_args(argv: list[str] | None = None) ->argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run tech job ELT pipeline")
    parser.add_argument(
        "--mode", choices=["FULL", "EXTRACT_ONLY", "TRANSFORM_ONLY"],
        default="FULL",
        help="Pipeline Execution Mode."
    )
    parser.add_argument(
        "--query",
        default="data engineer",
        help="Search by Job Name.",
    )
    parser.add_argument(
        "--num-pages",
        type=int,
        default=1,
        help="Number of pages to fetch.",
    )
    parser.add_argument(
        "--reprocess-run-id",
        type=uuid.UUID,
        default=None,
        help="Existing extraction run UUID to reprocess (required when --mode is TRANSFORM_ONLY).",
    )
    parser.add_argument(
        "--orphan-timeout-minutes",
        type=int,
        default=60,
        help="Minutes before a stuck RUNNING run is marked FAILED (default: 60).",
    )
    args = parser.parse_args(argv)
    if args.mode == "TRANSFORM_ONLY" and args.reprocess_run_id is None:
        parser.error("--reprocess-run-id is required when --mode is TRANSFORM_ONLY")
    if args.mode != "TRANSFORM_ONLY" and args.reprocess_run_id is not None:
        parser.error("--reprocess-run-id can only be used when --mode is TRANSFORM_ONLY")
    if args.num_pages < 1:
        parser.error("--num-pages must be >= 1")
    if args.orphan_timeout_minutes < 1:
        parser.error("--orphan-timeout-minutes must be >= 1")
    return args

def main(argv: list[str] | None = None):
    args = parse_args(argv)
    conn = database.get_connection()
    try:
        reprocess_run_id = str(args.reprocess_run_id) if args.reprocess_run_id else None
        result = run_pipeline(conn, 
                              mode=args.mode, 
                              query=args.query, 
                              num_pages=args.num_pages, 
                              reprocess_run_id=reprocess_run_id, 
                              orphan_timeout_minutes=args.orphan_timeout_minutes)
        print(result)
    finally:
        conn.close()

if __name__ == "__main__":
    main()