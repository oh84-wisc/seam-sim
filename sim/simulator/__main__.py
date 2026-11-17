"""`python -m simulator <명령>` 진입점 (sim/ 폴더에서 실행). 명령 설명은 commands.py 와 sim/COMMANDS.md."""
import sys

from simulator.commands import main

if __name__ == "__main__":
    sys.exit(main())
