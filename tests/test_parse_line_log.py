"""line_parser.parse_line_log 的解析行為測試。

執行方式（在 repo 根目錄）：
    python3 -m unittest discover -s tests
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import line_parser  # noqa: E402


class ParseLineLogTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def parse(self, chat_text, filename='chat.txt'):
        src = os.path.join(self.tmp_dir, filename)
        with open(src, 'w', encoding='utf-8') as f:
            f.write(chat_text)
        with contextlib.redirect_stdout(io.StringIO()):
            return line_parser.parse_line_log(src)

    def test_detected_names_do_not_leak_into_global_list(self):
        before = list(line_parser.SPECIAL_NAMES)
        self.parse('2026/01/22\n10:00\tZed Quux\thello\n10:01\tZed Quux\thi\n')
        self.assertEqual(line_parser.SPECIAL_NAMES, before)

    def test_names_from_one_file_do_not_affect_the_next(self):
        # 第一個檔案從系統訊息學到「Ann Lee」這個名字。
        self.parse('2026/01/22\n10:00\tAnn Lee已加入群組。\n', filename='a.txt')
        # 第二個檔案沒有這個成員；「Ann Lee 早安」應照一般規則以第一個空白切分。
        msgs = self.parse('2026/01/22\n10:00 Ann Lee 早安\n', filename='b.txt')
        self.assertEqual(msgs[0]['name'], 'Ann')
        self.assertEqual(msgs[0]['content'], 'Lee 早安')

    def test_tab_separated_message_ending_like_system_text_is_user_message(self):
        msgs = self.parse('2026/01/22\n10:00\tAlice\t他剛剛說：Bob已退出群組。\n')
        self.assertEqual(msgs[0]['type'], 'user')
        self.assertEqual(msgs[0]['name'], 'Alice')
        self.assertEqual(msgs[0]['content'], '他剛剛說：Bob已退出群組。')

    def test_system_message_without_tab_is_still_detected(self):
        msgs = self.parse('2026/01/22\n10:00\tAnn邀請Bob加入群組。\n')
        self.assertEqual(msgs[0]['type'], 'system')
        self.assertEqual(msgs[0]['name'], '')


if __name__ == '__main__':
    unittest.main()
