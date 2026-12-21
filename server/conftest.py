"""Settings shared by the whole suite."""
import pytest


@pytest.fixture(scope="session", autouse=True)
def _views_loaded_with_real_settings():
    """Import every view before a test can override ``REST_FRAMEWORK``.

    DRF views copy their defaults (pagination, throttles) when imported.  A
    module first imported inside ``override_settings`` kept the fake ones for
    the rest of the run, so results depended on the order of the tests.
    """
    import config.urls  # noqa: F401
