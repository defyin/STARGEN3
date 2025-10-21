class MongoClient:  # minimal stub for tests
    def __init__(self, *args, **kwargs):
        self._databases = {}

    def __getitem__(self, name):
        db = self._databases.setdefault(name, _FakeDB())
        return db


class _FakeDB(dict):
    def dereference(self, value):
        return None

