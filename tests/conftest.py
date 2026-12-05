import pytest


def pytest_collection_modifyitems(config, items):
    """Mark every test that reaches SOLIDWORKS (directly or through another fixture) as `sw`,
    so `pytest -m "not sw"` runs the offline checks in seconds."""
    for item in items:
        if "swpy" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.sw)


@pytest.fixture(scope="session")
def swpy():
    """Live SwPy client. Starts SOLIDWORKS (dev env) and loads the add-in if needed."""
    import harness          # pywin32 only needed for live tests
    return harness.SwPy()


@pytest.fixture
def session(request):
    """A fresh, test-specific session name."""
    return f"t-{request.node.name}"
