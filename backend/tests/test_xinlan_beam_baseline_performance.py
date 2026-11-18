"""Grouped baseline equivalence and event-loop isolation without a database."""
import asyncio
import threading
from unittest.mock import AsyncMock, patch

import pytest

from app.plugin.module_xinlan.resource import beam_history as history
from app.plugin.module_xinlan.resource.service import ResourceService


def samples():
    return [dict(id=i, product_category=category, yarn_spec=yarn, dye_meters=meters,
                 empty_beam_qty=qty, is_valid=valid, revision=2,
                 source_system="ERP", source_record_id=str(i), batch_no=str(i))
            for i, (category, yarn, meters, qty, valid) in enumerate([
                ("Ａ", " C 32 ", 1000, 1, True),
                ("A", "C32", 6000, 3, True),
                ("B", "C40", 4000, 2, True),
                ("B", "C40", 0, 1, True),
                ("B", "C40", 9999, 1, False),
                ("", "C32", 1000, 1, True),
            ], 1)]


def test_grouped_results_preserve_exact_means_samples_and_filtered_semantics():
    rows = samples()
    keys = sorted({(history.normalize_product(r['product_category']),
                    history.normalize_yarn_spec(r['yarn_spec'])) for r in rows})
    result = history.grouped_history_statistics(rows)
    assert result['groups'] == [history.summarize_history(rows, *k) for k in keys]
    for category, yarn in [('A', ' C32 '), ('missing', 'C32'), ('', 'C32')]:
        assert history.grouped_history_statistics(rows, product_category=category, yarn_spec=yarn)['groups'] == [
            history.summarize_history(rows, category, yarn)]
    assert history.grouped_history_statistics(rows, product_code='A')['groups'][0]['reason'] == 'NO_MATCH_KEY'
    duplicate = dict(rows[0], id=99)
    with pytest.raises(ValueError, match='重复有效历史批次'):
        history.grouped_history_statistics([*rows, duplicate])


def test_each_group_only_scans_its_own_rows():
    rows = [dict(samples()[0], id=i, product_category=str(i), batch_no=str(i)) for i in range(1000)]
    original = history.summarize_history
    sizes = []

    def counted(group, *key):
        sizes.append(len(group))
        return original(group, *key)

    with patch.object(history, 'summarize_history', counted):
        result = history.grouped_history_statistics(rows)
    assert len(result['groups']) == 1000
    assert sum(sizes) == len(rows)


def test_pure_calculation_runs_off_loop_and_database_stays_on_loop():
    async def run():
        loop_thread = threading.get_ident()
        released = threading.Event()
        worker_started = threading.Event()
        rows = samples()

        class Result:
            def mappings(self):
                return self

            def all(self):
                return rows

        async def execute(*args, **kwargs):
            assert threading.get_ident() == loop_thread
            return Result()

        session = AsyncMock()
        session.execute.side_effect = execute
        original = history.grouped_history_statistics

        def slow_calculate(*args, **kwargs):
            assert threading.get_ident() != loop_thread
            worker_started.set()
            assert released.wait(2), 'event loop could not service another task'
            return original(*args, **kwargs)

        with patch.object(history, 'grouped_history_statistics', slow_calculate):
            pending = asyncio.create_task(history.history_statistics(session, '1'))
            while not worker_started.is_set():
                await asyncio.sleep(0.001)
            # Represents another request being serviced while calculation runs.
            released.set()
            assert (await pending)['groups'] == original(rows)['groups']

        with patch.object(history, 'summarize_ledger_mean', side_effect=lambda *a: threading.get_ident()) as mean:
            assert await history.ledger_mean_fallback(session, '1') != loop_thread
            mean.assert_called_once()
        with patch('app.plugin.module_xinlan.resource.service.beam_meters_statistics', new=AsyncMock(return_value={})), \
             patch.object(history, 'ledger_baseline_groups', side_effect=lambda *a: threading.get_ident()):
            result = await ResourceService.beam_meters_baseline(session, '1')
            assert result['ledger_compatibility'] != loop_thread

    asyncio.run(run())
