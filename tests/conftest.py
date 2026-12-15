import os
import tempfile

os.environ["LOCAL_DATABASE_DIR"] = tempfile.mkdtemp(prefix="oceens-tests-")
os.environ["AUTH_MODE"] = "dev"


def pytest_collection_modifyitems(items):
    items.sort(key=lambda item: item.name == "test_every_route_of_the_routers_is_requested")
