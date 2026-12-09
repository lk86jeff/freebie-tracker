import io
import json
import unittest
from unittest.mock import patch

import notify


def offer(title, link, score=8, note=""):
    return {"title": title, "link": link, "score": score, "note": note}


def group_offers(items):
    return notify.group_offers(notify.group_links(items))


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(notify.os.environ, {}, clear=True))
        self.enterContext(patch.object(notify.urllib.request, "urlopen",
                                       side_effect=AssertionError("network disabled")))

    def test_semantic_only_sends_public_titles_and_notes(self):
        items = [offer("Example 春季域名促銷", "https://example.org/1", note="域名首年半價"),
                 offer("Example spring domain sale", "https://example.org/2")]
        response = {"choices": [{"message": {"content":
                    '{"groups": [{"ids": [1, 0], "merchant": "Example"}]}'}}]}
        with (
            patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": "test-key"}),
            patch.object(notify.urllib.request, "urlopen",
                         return_value=io.BytesIO(json.dumps(response).encode())) as request,
        ):
            self.assertEqual(group_offers(items), [items])
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(json.loads(payload["messages"][1]["content"]), [
            {"id": 0, "title": items[0]["title"], "note": items[0]["note"]},
            {"id": 1, "title": items[1]["title"], "note": ""},
        ])

    def test_semantic_receives_campaign_details_from_same_link_reposts(self):
        best = offer("本週推薦", "https://example.org/1", 9)
        details = offer("Example 春季活動", "https://example.org/1", 8, "網域首年半價")
        alternative = offer("Example 春季網域首年半價", "https://example.org/2", 7)
        response = {"choices": [{"message": {"content":
                    '{"groups": [{"ids": [0, 1], "merchant": "Example"}]}'}}]}
        with (
            patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": "test-key"}),
            patch.object(notify.urllib.request, "urlopen",
                         return_value=io.BytesIO(json.dumps(response).encode())) as request,
        ):
            self.assertEqual(group_offers([best, details, alternative]),
                             [[best, details, alternative]])
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(json.loads(payload["messages"][1]["content"])[0],
                         {"id": 0, "title": "本週推薦\nExample 春季活動", "note": "網域首年半價"})

    def test_non_text_notes_do_not_block_notifications_or_leave_the_host(self):
        items = [offer("Example 最新促銷", "https://example.org/1", note={"unexpected": "value"}),
                 offer("Example 春季促銷", "https://example.org/2", note=["unexpected", "value"])]
        response = {"choices": [{"message": {"content": '{"groups": []}'}}]}
        with (
            patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": "test-key"}),
            patch.object(notify.urllib.request, "urlopen",
                         return_value=io.BytesIO(json.dumps(response).encode())) as request,
        ):
            self.assertEqual(group_offers(items), [[items[0]], [items[1]]])
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual([item["note"] for item in json.loads(payload["messages"][1]["content"])],
                         ["", ""])

    def test_invalid_model_groups_fall_back_to_links(self):
        items = [offer("Deal", "https://example.org/1"), offer("Same link", "https://example.org/1"),
                 offer("Another deal", "https://example.org/2")]
        invalid_groups = [([0, 1], [1, 0]), ([True, 1],), ([0, 2],), ([0],)]
        for groups in invalid_groups:
            reply = json.dumps({"groups": [{"ids": g, "merchant": "Deal"} for g in groups]})
            response = {"choices": [{"message": {"content": reply}}]}
            with (
                self.subTest(groups=groups),
                patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": "test-key"}),
                patch.object(notify.urllib.request, "urlopen",
                             return_value=io.BytesIO(json.dumps(response).encode())),
                patch("builtins.print"),
            ):
                self.assertEqual(group_offers(items), [items[:2], items[2:]])

    def test_rejects_unshared_or_generic_merchant(self):
        items = [{"title": "ExampleHost 黑五 VPS", "note": ""},
                 {"title": "UnrelatedHost 黑五 VPS", "note": ""}]
        for merchant in ("ExampleHost", "黑五", "VPS"):
            reply = json.dumps({"groups": [{"ids": [0, 1], "merchant": merchant}]})
            with self.subTest(merchant=merchant):
                self.assertEqual(notify.parse_groups(reply, items), [])
        shared_substring = [{"title": "ExampleHost 黑五", "note": ""},
                            {"title": "AnotherHost 黑五", "note": ""}]
        reply = '{"groups": [{"ids": [0, 1], "merchant": "Host"}]}'
        self.assertEqual(notify.parse_groups(reply, shared_substring), [])
        separate_titles = [{"title": "Example\nHost", "note": ""},
                           {"title": "Example Host 黑五", "note": ""}]
        reply = '{"groups": [{"ids": [0, 1], "merchant": "Example Host"}]}'
        self.assertEqual(notify.parse_groups(reply, separate_titles), [])

    def test_semantic_timeout_still_uses_link_dedup(self):
        items = [offer("Same post", "https://example.org/1"), offer("Repost", "https://example.org/1"),
                 offer("Another offer", "https://example.org/2")]
        for error in (TimeoutError(), notify.http.client.IncompleteRead(b"{}")):
            with (
                self.subTest(error=type(error)),
                patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": "test-key"}),
                patch.object(notify.urllib.request, "urlopen", side_effect=error),
                patch("builtins.print"),
            ):
                self.assertEqual(group_offers(items), [items[:2], items[2:]])

    def test_keeps_redistribution_separate_from_official_offer(self):
        official = offer("ExampleHost 官方週末送額度", "https://example.org/1")
        share = offer("ExampleHost 免费分发50份", "https://example.org/2")
        recap = offer("ExampleHost 週末免費額度提醒", "https://example.org/3")
        limited = offer("ExampleHost 高速 API · 16 份 · 先到先得", "https://example.org/4")
        no_count = offer("ExampleHost 我來分發本週額度", "https://example.org/5")
        coupon_handoff = offer("ExampleHost 網友分發 100 份優惠碼", "https://example.org/6")
        community_handoff = offer("ExampleHost 第三方社群分發優惠碼", "https://example.org/7")
        unofficial_handoff = offer("ExampleHost 非官方的社群分發優惠碼", "https://example.org/8")
        forum_handoff = offer("ExampleHost 第三方論壇發放優惠碼", "https://example.org/9")
        english_handoff = offer("ExampleHost unofficial coupon giveaway", "https://example.org/10")
        independent = [share, limited, no_count, coupon_handoff, community_handoff, unofficial_handoff,
                       forum_handoff, english_handoff]
        with patch.object(notify, "semantic_matches", return_value=[[0, 1]]) as judge:
            self.assertEqual(group_offers([official, recap, *independent]),
                             [[official, recap], *([item] for item in independent)])
        judge.assert_called_once_with([[official], [recap]])

    def test_same_official_promo_code_can_be_reported_as_distribution(self):
        recap = offer("ExampleHost 官方優惠碼", "https://example.org/2")
        for headline in ("ExampleHost 官方分發 100 份優惠碼", "ExampleHost 分了 100 份優惠碼",
                         "ExampleHost 官方社群分發優惠碼",
                         "ExampleHost 官方向第三方開發者分發優惠碼",
                         "ExampleHost official coupon for third-party developers"):
            with self.subTest(headline=headline):
                official = offer(headline, "https://example.org/1")
                with patch.object(notify, "semantic_matches", return_value=[[0, 1]]) as judge:
                    self.assertEqual(group_offers([official, recap]), [[official, recap]])
                judge.assert_called_once_with([[official], [recap]])

    def test_content_delivery_is_not_community_redistribution(self):
        official = offer("ExampleHost 內容分發網路半價", "https://example.org/1")
        recap = offer("ExampleHost CDN 半價", "https://example.org/2")
        with patch.object(notify, "semantic_matches", return_value=[[0, 1]]) as judge:
            self.assertEqual(group_offers([official, recap]), [[official, recap]])
        judge.assert_called_once_with([[official], [recap]])

    def test_same_post_and_tracking_links_but_not_distinct_offers(self):
        first = offer("First", "https://www.v2ex.com/t/1?utm_source=news#reply2")
        same = offer("Edited headline", "https://www.v2ex.com/t/1#reply6")
        other = [
            offer("First", "https://www.v2ex.com/t/2"),
            offer("Free", "https://example.org/deal?plan=free"),
            offer("Pro", "https://example.org/deal?plan=pro"),
            offer("Plan A", "https://example.org/deals#a"),
            offer("Plan B", "https://example.org/deals#b"),
            offer("Missing link", ""),
            offer("Also missing link", ""),
        ]
        with patch.dict(notify.os.environ, {"OPENROUTER_API_KEY": ""}):
            self.assertEqual(group_offers([first, same, *other]),
                             [[first, same], *([item] for item in other)])

    def test_ranks_then_deduplicates_then_applies_top(self):
        winner = offer("RackNerd Black Friday sale", "https://example.org/1", 9)
        runner_up = offer("RackNerd 黑五大促", "https://example.org/2", 8)
        same_link = offer("RackNerd 同連結", winner["link"], 8)
        next_offer = offer("Next offer", "https://example.org/3", 7)
        low_score = offer("Too low", "https://example.org/4", 5)
        result = {
            "run": "20261122T120130Z", "input_count": 5, "raw_file": "test.json",
            "kept": [same_link, runner_up, next_offer, winner, low_score], "dropped": [],
        }
        with (
            patch.object(notify.sys, "argv", ["notify.py", "test.json"]),
            patch.object(notify, "MIN_SCORE", 6),
            patch.object(notify, "TOP", 2),
            patch.object(notify, "semantic_matches", return_value=[[0, 1]]),
            patch.dict(notify.os.environ, {"NOTIFY_DRY_RUN": "1"}),
            patch("builtins.open") as open_file,
            patch.object(notify.json, "load", return_value=result),
            patch.object(notify.urllib.request, "urlopen") as send,
            patch("builtins.print") as output,
        ):
            notify.main()
        message, = output.call_args.args
        self.assertIn("保留 5 筆，通知合併 2 筆重複，列出最高分 2 筆", message)
        self.assertIn("1. [9分] " + winner["title"], message)
        self.assertIn("2. [7分] " + next_offer["title"], message)
        self.assertNotIn("2. [8分] " + runner_up["title"], message)
        self.assertIn('另見：<a href="%s">%s</a>' % (runner_up["link"], runner_up["title"]),
                      message)
        self.assertNotIn(same_link["title"], message)
        self.assertNotIn(low_score["title"], message)
        open_file.assert_any_call(notify.RESULT)
        open_file.assert_any_call(notify.MARK)
        self.assertEqual(open_file.call_count, 2)
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
