"""Build entrypoint.

  uv run python -m scrapers [out_dir]              # daily (default)
  uv run python -m scrapers --continue [out_dir]   # resume today's partial run
  uv run python -m scrapers --all [out_dir]        # force everyone (ignore cache)

Exit codes: 0 = complete, 2 = published but incomplete (some member missed a
stage — CI should run `--continue`), 1 = hard failure (nothing published).
"""

import argparse
import logging
import os
import signal
import sys
import time

from scrapers.build import report, run, validate
from scrapers.fetch import Fetcher


def _on_signal(signum, frame):
    raise KeyboardInterrupt(signal.Signals(signum).name)


def install_signals():
    """SIGINT/SIGTERM/SIGHUP -> KeyboardInterrupt: we exit cleanly (logs flushed),
    with no cleanup. What was scraped is already on disk (run/membri) ->
    `--continue` resumes."""
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        s = getattr(signal, name, None)
        if s is not None:
            signal.signal(s, _on_signal)


def configure_logging(run_dir: str, to_stdout: bool) -> str:
    """Logfile (DEBUG — every request) + console. Console: INFO on stderr;
    with --stdout we move to stdout at DEBUG (see everything: steps + every request)."""
    os.makedirs(run_dir, exist_ok=True)
    log_file = os.path.join(run_dir, "scrape.log")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")
    file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler(sys.stdout if to_stdout else sys.stderr)
    console.setLevel(logging.DEBUG if to_stdout else logging.INFO)
    console.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(file_handler)
    root.addHandler(console)
    return log_file

if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="scrapers")
    ap.add_argument("out_dir", nargs="?", default="site/data")
    ap.add_argument("--run-dir", default="run")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--daily", action="store_const", dest="mode", const="daily")
    group.add_argument("--continue", action="store_const", dest="mode", const="continue")
    group.add_argument("--all", action="store_const", dest="mode", const="all")
    ap.add_argument("--stdout", action="store_true",
                    help="send the logs to stdout (default stderr)")
    ap.set_defaults(mode="daily")
    args = ap.parse_args()

    log_file = configure_logging(args.run_dir, args.stdout)
    logging.getLogger("demnitari.build").info("log: %s", log_file)
    install_signals()
    fetcher = Fetcher()
    start = time.monotonic()
    try:
        result = run(fetcher, args.out_dir, client="auto", mode=args.mode,
                     run_dir=args.run_dir)
        # validation = a step separate from the build; if it fails, we don't declare success
        if result["constituencies"]:
            validate(result["constituencies"])
    except KeyboardInterrupt as e:
        elapsed = int(time.monotonic() - start)
        logging.getLogger("demnitari.build").warning(
            "interrupted (%s) after %dm%02ds — the state is on disk, resume with --continue",
            e, elapsed // 60, elapsed % 60)
        print(f"\n=== INTERRUPTED ({e}) — resume with `just scrape --continue` ===")
        sys.exit(130)
    except Exception as e:
        elapsed = int(time.monotonic() - start)
        print(f"\n=== BUILD FAILED after {elapsed//60}m{elapsed%60:02d}s ===")
        print(f"requests: {fetcher.stats['requests']} (retries: {fetcher.stats['retries']})")
        print(f"error: {type(e).__name__}: {e}")
        sys.exit(1)
    missing = result["incomplete"]
    elapsed = int(time.monotonic() - start)
    print(f"\n=== BUILD OK in {elapsed//60}m{elapsed%60:02d}s (mode: {args.mode}) ===")
    print(f"requests: {fetcher.stats['requests']} (retries: {fetcher.stats['retries']})")
    for chamber, a in report(result["constituencies"]).items():
        print(f"{chamber}: {a['total']} | official email {a['official_email']} | "
              f"offices {a['offices']} | cv {a['cv']} | photo {a['photo']} | "
              f"phone {a['phone']} | personal email {a['personal_email']}")
    print(f"written: {args.out_dir}")

    if missing:
        print(f"INCOMPLETE: {len(missing)} members without stage1+stage2 -> run `--continue`")
        sys.exit(2)
    print("COMPLETE: all members passed")
