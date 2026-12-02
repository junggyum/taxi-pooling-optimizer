import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class StreamlitInputTests(unittest.TestCase):
    def test_address_search_shows_example_requests(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path), default_timeout=45).run()
        self.assertFalse(app.exception)

        app.radio[0].set_value("주소 검색").run()

        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        rows = app.data_editor[0].value
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows["passenger_id"].tolist(), [f"P{i:02d}" for i in range(1, 6)])
        addresses = rows["pickup_address"].tolist() + rows["dropoff_address"].tolist()
        self.assertTrue(all(address.startswith("서울특별시 노원구 ") for address in addresses))
        self.assertEqual(len(set(addresses)), 10)


if __name__ == "__main__":
    unittest.main()
