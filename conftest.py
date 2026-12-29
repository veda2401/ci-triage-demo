"""Attach pytest's exact (including parameterization) test ID to each JUnit case."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    report.user_properties.append(("pytest_nodeid", item.nodeid))
