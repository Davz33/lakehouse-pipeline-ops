import subprocess
import sys
from pathlib import Path

from lakehouse_pipeline_ops.loop import main as loop_main

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "bench":
        from lakehouse_pipeline_ops.bench import main as bench_main

        return bench_main(args[1:])
    if args and args[0] == "app":
        port = "8003"
        if len(args) >= 3 and args[1] == "--port":
            port = args[2]
        app = ROOT / "app" / "app.py"
        return subprocess.call(
            [sys.executable, "-m", "shiny", "run", str(app), "--port", port]
        )
    return loop_main(args)


if __name__ == "__main__":
    sys.exit(main())
