"""line_parser.parse_line_log 與 auto_detect_names 的行為測試。

執行方式（在 repo 根目錄）：
    python3 -m unittest discover -s tests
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

    def test_longer_name_wins_when_one_name_is_prefix_of_another(self):
        # 名單同時有「Bruce」與「Bruce Lin」時，要比對到較長的名字，
        # 否則「Lin」會被算進訊息內容。
        with mock.patch.object(line_parser, 'SPECIAL_NAMES', ['Bruce', 'Bruce Lin']):
            msgs = self.parse('2026/01/22\n10:00 Bruce Lin 早安\n')
        self.assertEqual(msgs[0]['name'], 'Bruce Lin')
        self.assertEqual(msgs[0]['content'], '早安')

    def test_special_name_with_surrounding_whitespace_still_matches(self):
        # 名單裡的名字若帶首尾空白，仍要比對得到（行首時間後的內容已去掉空白）。
        with mock.patch.object(line_parser, 'SPECIAL_NAMES', [' Ann Lee ']):
            msgs = self.parse('2026/01/22\n10:00 Ann Lee 早安\n')
        self.assertEqual(msgs[0]['name'], 'Ann Lee')
        self.assertEqual(msgs[0]['content'], '早安')

    def test_detected_names_do_not_leak_into_global_list(self):
        before = list(line_parser.SPECIAL_NAMES)
        text = '2026/01/22\n10:00\tZed Quux\thello\n10:01\tZed Quux\thi\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertIn('Zed Quux', detected)  # 確認真的有偵測到新名字，下面的比較才有意義
        self.parse(text)
        self.assertEqual(line_parser.SPECIAL_NAMES, before)

    def test_names_from_one_file_do_not_affect_the_next(self):
        # 第一個檔案從系統訊息學到「Ann Lee」這個名字。
        first = '2026/01/22\n10:00\tAnn Lee已加入群組。\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(first.splitlines(keepends=True))
        self.assertIn('Ann Lee', detected)  # 確認第一個檔案真的學到名字，下面的比較才有意義
        self.parse(first, filename='a.txt')
        # 第二個檔案沒有這個成員；「Ann Lee 早安」應照一般規則以第一個空白切分。
        msgs = self.parse('2026/01/22\n10:00 Ann Lee 早安\n', filename='b.txt')
        self.assertEqual(msgs[0]['name'], 'Ann')
        self.assertEqual(msgs[0]['content'], 'Lee 早安')

    def test_names_detected_in_a_file_are_used_when_parsing_that_file(self):
        # 同一個檔案先從系統訊息學到「Ann Lee」，後面以單空格分隔的訊息就要整段比對成名字，
        # 而不是在第一個空白切成「Ann」與「Lee 早安」。
        text = '2026/01/22\n10:00\tAnn Lee已加入群組。\n10:01 Ann Lee 早安\n'
        self.assertNotIn('Ann Lee', line_parser.SPECIAL_NAMES)  # 名字只能來自本檔偵測
        msgs = self.parse(text)
        user_msgs = [m for m in msgs if m['type'] == 'user']
        self.assertEqual(len(user_msgs), 1)
        self.assertEqual(user_msgs[0]['name'], 'Ann Lee')
        self.assertEqual(user_msgs[0]['content'], '早安')

    # 下面兩個測試只看最終結果：名字可能經名單比對、也可能經 Tab／雙空格切分取得。
    # 不經名單、只靠切分的路徑由 test_split_without_learned_names 單獨涵蓋。
    def test_tab_separated_message_ending_like_system_text_is_user_message(self):
        msgs = self.parse('2026/01/22\n10:00\tAlice\t他剛剛說：Bob已退出群組。\n')
        self.assertEqual(msgs[0]['type'], 'user')
        self.assertEqual(msgs[0]['name'], 'Alice')
        self.assertEqual(msgs[0]['content'], '他剛剛說：Bob已退出群組。')

    def test_double_space_message_ending_like_system_text_is_user_message(self):
        text = '2026/01/22\n10:00 Alice  我昨天看到Bob已加入群組。\n'
        msgs = self.parse(text)
        self.assertEqual(msgs[0]['type'], 'user')
        self.assertEqual(msgs[0]['name'], 'Alice')
        self.assertEqual(msgs[0]['content'], '我昨天看到Bob已加入群組。')
        # 名字偵測也不能把這行當成系統訊息，學到「Alice  我昨天看到Bob」這種含雙空格的名字。
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertEqual([n for n in detected if '  ' in n], [])

    def test_utf8_bom_does_not_hide_first_date(self):
        # 檔案開頭帶 UTF-8 BOM 時，第一行的日期仍要辨識得到。
        msgs = self.parse('﻿2026/01/22\n10:00\tAlice\t早安\n')
        self.assertEqual(msgs[0]['date'], '2026/01/22')

    def test_continuation_lines_join_previous_message(self):
        # 檔尾那則、以及後面還有下一則的多行訊息，兩處串接都要涵蓋。
        cases = [
            '2026/01/22\n10:00\tAlice\t第一行\n第二行\n',
            '2026/01/22\n10:00\tAlice\t第一行\n第二行\n10:01\tBob\t下一則\n',
        ]
        for text in cases:
            with self.subTest(text=text):
                msgs = self.parse(text)
                self.assertEqual(msgs[0]['content'], '第一行\n第二行')
                self.assertEqual(msgs[0]['lines_count'], 2)

    def test_listed_name_does_not_cut_a_longer_name(self):
        # 名單裡有「Bob」時，「Bobby 早安」的發話者仍是 Bobby，不會被截成 Bob＋「by 早安」。
        with mock.patch.object(line_parser, 'SPECIAL_NAMES', ['Bob']):
            msgs = self.parse('2026/01/22\n10:00 Bobby 早安\n10:01 Bob 午安\n10:02 Bob\n')
        # 最後一行名字獨占一行（名字後面就是行尾），也要比對成功、不丟例外。
        self.assertEqual([(m['name'], m['content']) for m in msgs],
                         [('Bobby', '早安'), ('Bob', '午安'), ('Bob', '')])

    def test_member_removed_by_another_is_system_message(self):
        text = '2026/01/22\n10:00 Ann已將Bob退出群組。\n'
        msgs = self.parse(text)
        self.assertEqual(msgs[0]['type'], 'system')
        self.assertEqual(msgs[0]['name'], '')
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertIn('Ann', detected)
        self.assertIn('Bob', detected)

    def test_split_without_learned_names(self):
        # 名單裡沒有這個名字時，改靠 Tab／雙空格切出名字與內容。
        cases = [
            ('2026/01/22\n10:00\tZed Q\t他剛剛說：Bob已退出群組。\n', 'Zed Q', '他剛剛說：Bob已退出群組。'),
            ('2026/01/22\n10:00 Zed Q  我昨天看到Bob已加入群組。\n', 'Zed Q', '我昨天看到Bob已加入群組。'),
            # 只切第一個分隔，內容裡的 Tab／雙空格保留原樣。
            ('2026/01/22\n10:00\tZed Q\ta\tb\n', 'Zed Q', 'a\tb'),
            ('2026/01/22\n10:00 Zed Q  a  b\n', 'Zed Q', 'a  b'),
        ]
        for text, name, content in cases:
            with self.subTest(text=text), \
                    mock.patch.object(line_parser, 'auto_detect_names', return_value=[]):
                msgs = self.parse(text)
                self.assertEqual(len(msgs), 1)
                self.assertEqual(msgs[0]['type'], 'user')
                self.assertEqual(msgs[0]['name'], name)
                self.assertEqual(msgs[0]['content'], content)

    def test_new_member_whose_name_extends_a_known_name_is_system_message(self):
        # 「林立皋 Eric」在名單內；名字更長的新成員加入，仍是系統訊息，且學到完整名字。
        text = '2026/01/22\n10:10 林立皋 Eric Chen已加入群組。\n'
        msgs = self.parse(text)
        self.assertEqual(msgs[0]['type'], 'system')
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertIn('林立皋 Eric Chen', detected)

    def test_system_message_after_leading_tab_is_detected(self):
        # 時間後面的 Tab 會在解析前被去掉，名字與內容之間沒有 Tab，照系統訊息樣式判斷。
        msgs = self.parse('2026/01/22\n10:00\tAnn邀請Bob加入群組。\n')
        self.assertEqual(msgs[0]['type'], 'system')
        self.assertEqual(msgs[0]['name'], '')

    def test_tab_between_name_and_system_like_text_is_user_message(self):
        # 對照組：名字與內容之間有 Tab，就是一般訊息，即使內容長得像系統訊息。
        msgs = self.parse('2026/01/22\n10:00\tAnn\t已加入群組。\n')
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]['type'], 'user')
        self.assertEqual(msgs[0]['name'], 'Ann')

    def test_system_message_stays_system_after_name_is_learned(self):
        # 「Ann Lee」會被 auto_detect_names 從系統訊息學進名單；學進名單後，
        # 名字後面直接接「已退出群組。」仍要判成系統訊息，不能被當成 Ann Lee 說的話。
        text = '2026/01/22\n10:00 Ann Lee已退出群組。\n10:01 Ann Lee已加入群組。\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertIn('Ann Lee', detected)  # 確認名字真的被學進名單，這個測試才有意義
        msgs = self.parse(text)
        self.assertEqual([m['type'] for m in msgs], ['system', 'system'])
        self.assertEqual([m['name'] for m in msgs], ['', ''])

    def test_system_message_is_not_also_split_as_single_space_candidate(self):
        # 系統訊息取完名字就不再走單空格切分；否則「Kai邀請Ann Lee加入群組。」等三種
        # 不同後續各出現兩次，會讓「Kai邀請Ann」湊滿 6 次、多樣性 3 而被誤學成名字。
        rows = [f'10:0{i} Kai邀請Ann {who}加入群組。'
                for i, who in enumerate(['Lee', 'Wu', 'Ho', 'Lee', 'Wu', 'Ho'])]
        text = '2026/01/22\n' + '\n'.join(rows) + '\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertIn('Ann Lee', detected)  # 確認系統訊息的名字有被學到
        self.assertNotIn('Kai邀請Ann', detected)

    def test_names_from_system_message_with_spaces_are_stripped(self):
        # 系統樣式的 (.*) 會連同「邀請」「加入群組。」前後的單空格一起抓進來，要去掉才是名字
        text = '2026/01/22\n10:00 Bob 邀請 Carol 加入群組。\n10:01 Dan 已加入群組。\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        for name in ('Bob', 'Carol', 'Dan'):
            self.assertIn(name, detected)
        self.assertEqual([n for n in detected if n != n.strip()], [])

    def test_system_message_without_name_does_not_learn_empty_name(self):
        text = '2026/01/22\n10:00 已加入群組。\n10:01 Bob 早安\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertNotIn('', detected)

    def test_line_matching_two_system_patterns_uses_only_the_first(self):
        # 這行同時符合「已加入群組。」與「邀請…加入群組。」兩個樣式；只套用第一個符合的樣式，
        # 不會再把第二個樣式切出的片段（A、B已）也學成名字。
        text = '2026/01/22\n10:00 A邀請B已加入群組。\n'
        with contextlib.redirect_stdout(io.StringIO()):
            detected = line_parser.auto_detect_names(text.splitlines(keepends=True))
        self.assertNotIn('A', detected)
        self.assertNotIn('B已', detected)


if __name__ == '__main__':
    unittest.main()
