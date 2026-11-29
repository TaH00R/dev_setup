"""Give CI tests a canonical temp path across Windows short names and macOS links."""

import os
from pathlib import Path


def main() -> None:
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as output:
        for name in ("TMPDIR", "TEMP", "TMP"):
            print(f"{name}={runner_temp}", file=output)


if __name__ == "__main__":
    main()
