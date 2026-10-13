"""Allow `python -m tac ...` as an alias for the `tac` command."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
