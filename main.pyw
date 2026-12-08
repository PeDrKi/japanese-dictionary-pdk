import sys, os, logging
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app_paths import log_path as _log_path

# Chế độ ngầm: chỉ đồng bộ rồi thoát (không import giao diện). App tự gọi khi đóng cửa sổ.
if "--sync-only" in sys.argv:
    import logging as _lg
    _lg.basicConfig(level=_lg.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    handlers=[_lg.FileHandler(_log_path(), encoding="utf-8")])
    from infrastructure.sync_worker import run as _run_sync
    sys.exit(_run_sync())

# ── Logging setup ─────────────────────────────────────────────────────────────
LOG_PATH = _log_path()
_handlers = [logging.FileHandler(LOG_PATH, encoding="utf-8")]
if sys.stdout is not None:                      # bản .exe không có cửa sổ console → stdout là None
    _handlers.append(logging.StreamHandler(sys.stdout))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=_handlers,
)
logger = logging.getLogger(__name__)

from database.db import init_db, check_and_repair
from ui.app import App
from application.stats_service import StatsService
from application.card_service import CardService
from application.deck_service import DeckService
from application.study_service import StudyService
from application.decomposition_service import DecompositionService
from application.radical_service import RadicalService
from infrastructure.db.sqlite_repositories import (
    SqliteStatsRepository, SqliteCardRepository, SqliteDeckRepository,
    SqliteStudySessionRepository, SqliteRadicalRepository, SqliteUserDecompositionRepository,
    SqliteMaterialRepository,
)
from infrastructure.kanji_ids import FileKanjiIdsRepository


def main():
    logger.info("App starting...")

    # ── Integrity check before anything else ──────────────────────────────────
    was_ok, integrity_msg = check_and_repair()
    if not was_ok:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw()
        messagebox.showwarning("Cảnh báo Database", integrity_msg)
        root.destroy()
        logger.warning(f"DB integrity issue: {integrity_msg}")

    try:
        init_db()
    except Exception as e:
        logger.critical(f"Failed to init DB: {e}")
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw()
        messagebox.showerror("Lỗi khởi động",
            f"Không thể khởi tạo database:\n{e}\n\nKiểm tra file app.log:\n{LOG_PATH}")
        sys.exit(1)

    # ── Composition root: wire concrete implementations here, nowhere else ──
    stats_service         = StatsService(SqliteStatsRepository())
    card_service          = CardService(SqliteCardRepository())
    deck_service          = DeckService(SqliteDeckRepository())
    study_service         = StudyService(SqliteStudySessionRepository())
    decomposition_service = DecompositionService(FileKanjiIdsRepository(), SqliteUserDecompositionRepository())
    radical_service        = RadicalService(SqliteRadicalRepository())
    from application.material_service import MaterialService
    material_service      = MaterialService(SqliteMaterialRepository(), card_service, deck_service)

    app = App(stats_service=stats_service, card_service=card_service,
              deck_service=deck_service, study_service=study_service,
              decomposition_service=decomposition_service,
              radical_service=radical_service, material_service=material_service)
    if os.name == "nt":                          # CTk tự đặt icon mặc định sau ~200ms → đặt lại icon của app sau đó
        def _set_icon():
            try:
                from app_paths import resource_path
                app.iconbitmap(resource_path("assets", "app.ico"))
            except Exception:
                pass
        app.after(300, _set_icon)
    app.mainloop()
    logger.info("App closed.")


if __name__ == "__main__":
    main()
