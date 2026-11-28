"""`python -m quality` rebuilds coverage and prints the trust report."""
import sys

from quality.checks import DEFAULT_DB, main

main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB)
