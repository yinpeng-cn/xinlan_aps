import io


def test_setup_logging_reconfigures_text_console_to_utf8(monkeypatch):
    from app.core import logger as logger_module

    stream = io.TextIOWrapper(io.BytesIO(), encoding="gbk", errors="strict")
    monkeypatch.setattr(logger_module.sys, "stdout", stream)

    logger_module.cleanup_logging()
    logger_module.setup_logging()

    assert stream.encoding.lower().replace("-", "") == "utf8"

    logger_module.cleanup_logging()
