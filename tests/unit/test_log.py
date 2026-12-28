import logging

from myneta import log


def test_password_never_reaches_logs_or_ui(tmp_path):
    log.setup_logging(tmp_path, console=False)
    logger = logging.getLogger("myneta.test")
    logger.error("could not reach postgresql://postgres:s3cret@localhost:5433/myneta")
    logging.getLogger("myneta.pages").info("candidate page")
    try:
        raise RuntimeError("postgresql://postgres:s3cret@localhost/x")
    except RuntimeError:
        logger.exception("failed")
    for h in logging.getLogger("myneta").handlers:
        h.flush()
    written = {f.name: f.read_text(encoding="utf-8") for f in tmp_path.iterdir()}
    assert all("s3cret" not in t for t in written.values()) and "s3cret" not in str([*log.recent, *log.events])
    assert "candidate page" in written["crawl.log"] and "candidate page" not in written["app.log"]
    assert "could not reach" in written["errors.log"]


def test_history_survives_a_restart_and_skips_tracebacks(tmp_path):
    log.setup_logging(tmp_path, console=False)
    logging.getLogger("myneta.manager").info("Finished bonds: 66 pages read")
    logging.getLogger("myneta.pages").info("bonds page 1.2s")
    try:
        raise ValueError("odd")
    except ValueError:
        logging.getLogger("myneta.engine").exception("Worker stopped")
    log.setup_logging(tmp_path, console=False)
    assert [e["text"] for e in log.events] == ["Finished bonds: 66 pages read", "Worker stopped"]
    assert log.events[0]["date"][:2] == "20" and log.events[1]["level"] == "ERROR"
