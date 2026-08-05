from types import SimpleNamespace


def test_disabled_plugin_modules_are_not_registered(monkeypatch):
    from app.core import discover

    monkeypatch.setattr(
        discover,
        "settings",
        SimpleNamespace(DISABLED_PLUGIN_MODULE_SET={"module_schedule"}),
    )

    router = discover.get_dynamic_router()
    paths = [route.path for route in router.routes]

    assert not any(path.startswith("/schedule") for path in paths)


def test_disabled_plugin_modules_are_not_discovered_as_models(monkeypatch):
    from app.core.base_model import MappedBase
    from app.utils import import_util

    import_util.ImportUtil.find_models.cache_clear()
    monkeypatch.setattr(
        import_util,
        "settings",
        SimpleNamespace(DISABLED_PLUGIN_MODULE_SET={"module_schedule", "module_process"}),
    )

    models = import_util.ImportUtil.find_models(MappedBase)
    table_names = {model.__tablename__ for model in models}

    assert "schedule_task" not in table_names
    assert "fact_production_raw" not in table_names


def test_disabled_schedule_module_skips_legacy_init_data(monkeypatch):
    from app.scripts import initialize

    monkeypatch.setattr(
        initialize,
        "settings",
        SimpleNamespace(DISABLED_PLUGIN_MODULE_SET={"module_schedule"}),
    )

    assert not initialize.InitializeData().should_init_schedule_demo_data()
