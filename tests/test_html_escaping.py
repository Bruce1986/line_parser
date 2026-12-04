"""line_parser.generate_html 的 HTML 跳脫測試。

執行方式（在 repo 根目錄）：
    python3 -m unittest discover -s tests

時間字串（msg['time']）由 time_pattern 擷取，只會是數字、冒號與「上午」「下午」，
輸入無法讓它含 HTML 特殊字元，所以它的跳脫沒有對應測試。
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import line_parser  # noqa: E402

PAYLOAD = '<img src=x onerror=alert(1)>'
ESCAPED_PAYLOAD = '&lt;img src=x onerror=alert(1)&gt;'


class GenerateHtmlEscapingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        # 不指定檔案時 generate_html 會掃 SOURCE_DIR 並在旁邊寫 .html；
        # 導向暫存目錄，避免任何情況下寫進 repo。
        source_dir_patch = mock.patch.object(line_parser, 'SOURCE_DIR', self.tmp_dir)
        source_dir_patch.start()
        self.addCleanup(source_dir_patch.stop)
        # parse_line_log 會改寫全域 SPECIAL_NAMES，每條測試結束後還原。
        names_patch = mock.patch.object(
            line_parser, 'SPECIAL_NAMES', list(line_parser.SPECIAL_NAMES))
        names_patch.start()
        self.addCleanup(names_patch.stop)

    def render(self, chat_text, filename='chat.txt'):
        """把 chat_text 寫成暫存檔、跑 generate_html，回傳輸出的 HTML 字串。"""
        src = os.path.join(self.tmp_dir, filename)
        with open(src, 'w', encoding='utf-8') as f:
            f.write(chat_text)
        with contextlib.redirect_stdout(io.StringIO()):
            line_parser.generate_html(src)
        out = os.path.splitext(src)[0] + '.html'
        self.assertTrue(os.path.exists(out), '沒有產生 HTML 輸出檔')
        with open(out, encoding='utf-8') as f:
            return f.read()

    def test_date_line_with_markup_is_escaped(self):
        output = self.render(f'2026/01/22 {PAYLOAD}\n10:00\tAlice\thello\n')
        self.assertNotIn(PAYLOAD, output)
        self.assertIn(
            f'<div class="date-divider"><span>2026/01/22 {ESCAPED_PAYLOAD}</span></div>',
            output)

    @unittest.skipIf(os.name == 'nt', 'Windows 檔名不能含 < >')
    def test_filename_with_markup_is_escaped(self):
        output = self.render('2026/01/22\n10:00\tAlice\thello\n', filename=f'{PAYLOAD}.txt')
        self.assertNotIn(PAYLOAD, output)
        self.assertIn(f'<div class="file-header">檔案：{ESCAPED_PAYLOAD}.txt</div>', output)

    def test_avatar_initial_is_escaped(self):
        output = self.render('2026/01/22\n10:00\t<b>Mallory\thello\n')
        self.assertRegex(output, r'<div class="avatar color-\d">&lt;</div>')
        self.assertNotRegex(output, r'<div class="avatar color-\d"><</div>')

    def test_sender_name_is_escaped(self):
        output = self.render(f'2026/01/22\n10:00\t{PAYLOAD}\thello\n')
        self.assertNotIn(PAYLOAD, output)
        self.assertIn(f'<div class="sender-name">{ESCAPED_PAYLOAD}</div>', output)

    def test_message_content_is_escaped(self):
        output = self.render(f'2026/01/22\n10:00\tAlice\tlook {PAYLOAD}\n')
        self.assertNotIn(PAYLOAD, output)
        self.assertIn(f'look {ESCAPED_PAYLOAD}</div>', output)

    def test_system_message_content_is_escaped(self):
        output = self.render(f'2026/01/22\n10:00 {PAYLOAD}已加入群組。\n')
        self.assertNotIn(PAYLOAD, output)
        self.assertIn(f'{ESCAPED_PAYLOAD}已加入群組。 <span', output)

    def test_url_cannot_break_out_of_href_attribute(self):
        output = self.render(
            '2026/01/22\n10:00\tAlice\tsee https://example.com/"onmouseover="alert(1)\n')
        self.assertNotIn('"onmouseover="', output)
        self.assertIn(
            '<a href="https://example.com/&quot;onmouseover=&quot;alert(1)"', output)


if __name__ == '__main__':
    unittest.main()
