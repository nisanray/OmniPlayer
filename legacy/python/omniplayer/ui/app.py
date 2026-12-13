"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .. import __app_name__, __version__
from ..core.config import Config
from ..engines import create_engine
from .main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("OmniPlayer")

    config = Config()
    engine, error = create_engine(str(config.get("general.engine", "auto")))
    initial_files = [a for a in argv[1:] if not a.startswith("-")]
    window = MainWindow(config, engine, engine_error=error,
                        initial_files=initial_files)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
