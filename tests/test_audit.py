import tempfile
import unittest
from pathlib import Path
from alumicitadel.audit import AuditStore
from alumicitadel.tasks import Event

class AuditTests(unittest.TestCase):
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.db"
            AuditStore(path).append(Event("task", "actor", "submitted"))
            self.assertEqual(AuditStore(path).read()[0][2:], ("task", "actor", "submitted"))

    def test_order_and_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            store = AuditStore(Path(folder) / "audit.db")
            store.append(Event("one", "actor", "submitted"))
            store.append(Event("two", "actor", "submitted"))
            self.assertEqual(store.read(1)[0][2], "two")
            with self.assertRaises(ValueError):
                store.read(-1)

    def test_parameterized_input(self):
        with tempfile.TemporaryDirectory() as folder:
            store = AuditStore(Path(folder) / "audit.db")
            value = "'; DROP TABLE audit; --"
            store.append(Event("task", value, "denied"))
            self.assertEqual(store.read()[0][3], value)
