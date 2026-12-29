import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import server


class ClassScheduleTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        patcher = mock.patch.object(server, 'DB_FILE', os.path.join(self.temp_dir.name, 'attendance.db'))
        patcher.start()
        self.addCleanup(patcher.stop)
        server.init_database()
        with sqlite3.connect(server.DB_FILE) as conn:
            conn.execute("INSERT INTO classes (class_id, class_name, start_date) VALUES ('A', 'Class A', '2026-01-01')")
            conn.execute("INSERT INTO classes (class_id, class_name, start_date) VALUES ('B', 'Class B', '2026-01-01')")
            conn.executemany(
                'INSERT INTO sessions (session_id, class_id, session_number, session_date) VALUES (?, ?, ?, ?)',
                [(1, 'A', 1, '2026-01-01'), (2, 'A', 2, '2026-01-10'), (3, 'B', 1, '2026-01-01')]
            )
            conn.execute(
                "INSERT INTO checkins (session_id, student_id, class_id, check_type, check_time) "
                "VALUES (1, 'S1', 'A', 'in', '2026-01-01T10:00:00')"
            )

    def update_class(self, data):
        handler = object.__new__(server.AttendanceHandler)
        handler.get_post_data = mock.Mock(return_value=data)
        handler.send_json = mock.Mock()
        handler.send_error_json = mock.Mock()
        handler.update_class('A')
        return handler

    def test_change_shifts_all_dates_without_changing_attendance_or_other_classes(self):
        handler = self.update_class({'start_date': '2026-01-04'})
        handler.send_json.assert_called_once_with({'success': True})
        with sqlite3.connect(server.DB_FILE) as conn:
            self.assertEqual(conn.execute("SELECT start_date FROM classes WHERE class_id = 'A'").fetchone()[0], '2026-01-04')
            self.assertEqual(conn.execute('SELECT session_id, session_date FROM sessions ORDER BY session_id').fetchall(),
                             [(1, '2026-01-04'), (2, '2026-01-13'), (3, '2026-01-01')])
            self.assertEqual(conn.execute('SELECT session_id, check_time FROM checkins').fetchall(),
                             [(1, '2026-01-01T10:00:00')])

    def test_invalid_or_empty_date_does_not_change_any_data(self):
        for value in ('invalid', ''):
            with self.subTest(value=value):
                handler = self.update_class({'start_date': value, 'class_name': 'Changed'})
                handler.send_error_json.assert_called_once()
                with sqlite3.connect(server.DB_FILE) as conn:
                    self.assertEqual(conn.execute("SELECT class_name, start_date FROM classes WHERE class_id = 'A'").fetchone(),
                                     ('Class A', '2026-01-01'))
                    self.assertEqual(conn.execute('SELECT session_date FROM sessions WHERE session_id = 1').fetchone()[0],
                                     '2026-01-01')

    def test_missing_original_date_uses_first_session_as_anchor(self):
        with sqlite3.connect(server.DB_FILE) as conn:
            conn.execute("UPDATE classes SET start_date = '' WHERE class_id = 'A'")
        handler = self.update_class({'start_date': '2026-01-05'})
        handler.send_json.assert_called_once_with({'success': True})
        with sqlite3.connect(server.DB_FILE) as conn:
            self.assertEqual(conn.execute("SELECT session_date FROM sessions WHERE class_id = 'A' ORDER BY session_number").fetchall(),
                             [('2026-01-05',), ('2026-01-14',)])

    def test_change_with_google_sheet_and_another_class(self):
        with mock.patch.object(server.google_service, 'extract_spreadsheet_id', return_value='sheet-a'):
            handler = self.update_class({'start_date': '2026-01-04', 'google_sheet_url': 'https://example.com/sheet'})
        handler.send_json.assert_called_once_with({'success': True})
        with sqlite3.connect(server.DB_FILE) as conn:
            self.assertEqual(conn.execute("SELECT start_date, google_sheet_url FROM classes WHERE class_id = 'A'").fetchone(),
                             ('2026-01-04', 'https://example.com/sheet'))


if __name__ == '__main__':
    unittest.main()
