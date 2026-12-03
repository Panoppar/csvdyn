"""PyInstaller entry point. Must import csvdyn as a package (not run
gui.py directly) so gui.py's relative imports (`from . import ...`) work
inside the frozen build.
"""

from csvdyn.gui import main

if __name__ == "__main__":
    main()
