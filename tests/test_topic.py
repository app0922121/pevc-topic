"""不联网。用法: python3 -m unittest discover tests"""
import contextlib, datetime as dt, importlib.util, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / "scripts" / "topic.py"
spec = importlib.util.spec_from_file_location("topic", S)
T = importlib.util.module_from_spec(spec); spec.loader.exec_module(T)

CARD = """# 选题单
推荐：选题 1。有新公告
没查到、取不到的：无

## 选题1 回购期限 · 解读
- 谁在问：创始人，年底没上市会怎样
- 主推句：协议里那个日期，比估值更要紧
- **标题**：年底没上市，投资人能做什么 / 回购那天到了会怎样 / 先翻协议里的这个日期
- 原文：某公告 2026-12-21 http://static.cninfo.com.cn/a.pdf 已读
- 原话：有权要求回购
- 律师多讲什么：到期后的三步
- 看完改什么：把日期改成可顺延
- 最弱的地方：对面还没回应
- 红线：黄
"""


def cli(*a):
    r = subprocess.run([sys.executable, "-B", str(S), *map(str, a)], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def quiet(f, *a):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        c = f(*a)
    return c, b.getvalue()


class Check(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = Path(t.name)

    def run_(self, text):
        p = self.d / "a.md"; p.write_text(text, encoding="utf-8"); return cli("check", p)

    def test_good(self):
        self.assertEqual(self.run_(CARD)[0], 0, self.run_(CARD)[1])

    def test_broken(self):
        for a, b, w in (("- 红线：黄\n", "", "缺「红线」"), ("协议里那个日期，比估值更要紧", "长" * 26, "最多 25"), ("回购那天到了会怎样", "标" * 27, "最多 26"),
                        ("http://static.cninfo.com.cn/a.pdf ", "", "要有链接"), ("已读", "", "还是未读"), ("年底没上市，投资人能做什么", "我经手的客户签完就完了", "身份"),
                        ("协议里那个日期", "这条一定会输", "绝对化")):
            self.assertIn(a, CARD); c, o = self.run_(CARD.replace(a, b)); self.assertEqual(c, 1, o); self.assertIn(w, o)

    def test_hedge_ok(self):
        self.assertEqual(self.run_(CARD.replace("已读", "读了条款段"))[0], 0)
        self.assertEqual(self.run_(CARD.replace("协议里那个日期", "他不一定要赔"))[0], 0)
        self.assertIn("缺「没查到、取不到的」", self.run_(CARD.replace("没查到、取不到的：无\n", ""))[1])

    def test_no_public_source_is_allowed(self):
        self.assertEqual(self.run_(CARD.replace("某公告 2026-12-21 http://static.cninfo.com.cn/a.pdf 已读", "没有公开原文（查过巨潮）"))[0], 0)

    def test_not_checked(self):
        for a in (("check", self.d / "无.md"), ("check", self.d), ("radar", "--days", "0"), ("radar", "--days", "x"), ()):
            c, o = cli(*a); self.assertEqual(c, 2, o); self.assertNotIn("Traceback", o)
        c, o = self.run_("没有卡片"); self.assertEqual(c, 2)


    def test_wording_is_only_a_hint(self):
        c, o = self.run_(CARD.replace("到期后的三步", "七成的协议都没人看这条")); self.assertEqual(c, 0, o)
        self.assertIn("找一次反例", o); self.assertIn("谁里面的多少", o)
        self.assertIn("0 处看一眼", self.run_(CARD.replace("到期后的三步", "首次公开发行前的所有权和成熟期"))[1])


class Hook(unittest.TestCase):
    def test_bank(self):
        b = json.loads(T.BANK.read_text(encoding="utf-8"))["items"]
        self.assertEqual(len({x["id"] for x in b}), len(b)); self.assertEqual(len(b), 22)
        for x in b:
            self.assertTrue(x["hooks"] and x["angle"] and x["clause"]); [T.re.compile(h) for h in x["hooks"]]

    def test_hook(self):
        with tempfile.TemporaryDirectory() as t:
            m, l = Path(t) / "m.txt", Path(t) / "l.csv"
            m.write_text("# 小结\n\n## 2026-12-25｜甲公告\nhttp://x\n- 反稀释：未能于2031年12月31日前上市。投资方进行增资、减资、合并\n- 没读成：乙", encoding="utf-8")
            self.assertEqual(cli("ledger", "add", l, "--pitch", "先看那个日期", "--old", "PV-06")[0], 0)
            self.assertEqual(cli("ledger", "add", l, "--pitch", "x", "--old", "PV-99")[0], 2)
            c, o = cli("hook", m, "--ledger", l); self.assertEqual(c, 0, o)
            hit, cold = o.split("# 这次没碰上的")
            self.assertIn("PV-06", hit); self.assertIn("先看那个日期", hit); self.assertIn("甲公告", hit); self.assertIn("没取全", cold)
            self.assertNotIn("PV-09", hit); self.assertNotIn("PV-05", hit)  # 分类名和顺带一提的减资不算
            self.assertIn("没给台账", cli("hook", m)[1])
            m.write_text("- 取不到：断网", encoding="utf-8"); self.assertEqual(cli("hook", m)[0], 2)
            m.write_bytes(b"\xff\xfe\x00"); c, o = cli("hook", m); self.assertEqual(c, 2); self.assertNotIn("Traceback", o)
            self.assertEqual(cli("hook", Path(t) / "无")[0], 2)


class Due(unittest.TestCase):
    def test_due(self):
        src = T.UPDATE.read_text(encoding="utf-8"); self.assertEqual(len(T.DUE_ROW.findall(src)), 3)
        self.addCleanup(setattr, T, "UPDATE", T.UPDATE)
        with tempfile.TemporaryDirectory() as t:
            T.UPDATE = Path(t) / "u.md"  # 只动副本
            T.UPDATE.write_text(T.re.sub(r"20\d\d-\d\d-\d\d", str(dt.date.today() - dt.timedelta(days=30)), src), encoding="utf-8")
            c, o = quiet(T.due, None); self.assertEqual(c, 1); self.assertIn("1 样到期", o); self.assertIn("正在变的规则", o)
            self.assertEqual(quiet(T.due, "正在变的规则")[0], 0); self.assertEqual(quiet(T.due, None)[0], 0)
            self.assertEqual(quiet(T.due, "乱写")[0], 2)
            T.UPDATE.write_text("空的", encoding="utf-8"); self.assertEqual(quiet(T.due, None)[0], 2)


class Ledger(unittest.TestCase):
    def test_ledger(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "条款底稿" / "选题台账.csv"
            self.assertIn("还不存在", cli("ledger", "list", p)[1])
            old = (dt.date.today() - dt.timedelta(days=90)).isoformat()
            p.parent.mkdir(); p.write_text(f"date,pitch\n{old},旧题\n坏日期,某题", encoding="utf-8")
            cli("ledger", "add", p, "--pitch", "新题，带逗号"); cli("ledger", "add", p, "--pitch", "新题，带逗号")
            c, o = cli("ledger", "list", p)
            self.assertEqual((c, o.count("新题，带逗号")), (0, 1)); self.assertNotIn("旧题", o); self.assertIn("日期读不懂", o)
            self.assertEqual(cli("ledger", "add", p)[0], 2)
            p.write_text("a,b\n1,2\n"); self.assertEqual(cli("ledger", "list", p)[0], 2)


class Net(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, T, "get", T.get); self.addCleanup(setattr, T, "bili", T.bili)

    def test_radar(self):
        ms = int(dt.datetime.now().timestamp() * 1000)
        def get(url, *a, **k):
            if "cninfo" in url:
                return json.dumps({"announcements": [{"announcementTime": ms, "announcementTitle": f"甲：关于<em>回购</em>{x}", "adjunctUrl": x} for x in ("权利的公告", "股权激励限制性股票")]})
            return f'<li><a href="/zixun/xiangqing/1.html">公司法解释</a><i>{dt.date.today()}</i></li><li><a href="/zixun/xiangqing/2.html">交通</a><i>{dt.date.today()}</i></li>'
        T.get = get; c, o = quiet(T.radar, 14)
        self.assertEqual(c, 0, o); self.assertIn("关于回购权利的公告", o); self.assertNotIn("限制性股票｜", o); self.assertIn("公司法解释", o); self.assertIn("没取全", o)
        self.assertEqual(o.count("｜交通｜"), 1)  # 只有「司法解释」一栏全列，其余按关键词筛

    def test_changed_or_blocked_is_not_silence(self):
        for bad in ("<html>稍候</html>", "{}"):
            T.get = lambda *a, **k: bad
            c, o = quiet(T.radar, 14); self.assertEqual(c, 1); self.assertEqual(o.count("别当作没有消息"), len(sum(T.CNINFO.values(), [])) + 4)

    def test_excerpts(self):
        t = ("本公司及董事会全体成员承担个别及连带责任。投资方享有回购权、反稀释权、优先清算权等权利。投资人在知晓后36个月内有权要求甲公司回购全部股权。"
             "实际控制人同意就回购款承担连带责任保证。公司回购义务以协议为准。")
        g = T.excerpts(t); s = [x for v in g.values() for x in v]
        self.assertIn("36个月", g["回购"][0][1]); self.assertFalse(any("个别及连带" in x for _, x in s))
        self.assertEqual(len({x for _, x in s}), len(s)); self.assertTrue(any("反稀释" in k and "清算优先" in k for k, _ in s)); self.assertIn("个人担责", g)

    def test_mine(self):
        self.addCleanup(setattr, T, "pdf_text", T.pdf_text); self.addCleanup(setattr, T.shutil, "which", T.shutil.which)
        T.shutil.which = lambda x: "/x"
        ms = int(dt.datetime.now().timestamp() * 1000)
        T.get = lambda *a, **k: json.dumps({"announcements": [{"announcementTime": ms, "announcementTitle": x, "adjunctUrl": x} for x in ("甲增资公告", "乙增资公告")]})
        def text(u):
            if "乙" in u: raise ValueError("可能是扫描件")
            return "投资人有权在12个月内要求公司回购股权。投资人享有领售权。"
        T.pdf_text = text; c, o = quiet(T.mine, 30)
        self.assertEqual(c, 1); self.assertIn("12个月", o); self.assertIn("没读成：乙", o); self.assertIn("领售 1 份", o)
        c, o = quiet(T.mine, 30, "领售"); self.assertNotIn("12个月", o); self.assertIn("领售权", o)
        with self.assertRaises(T.Bad): T.mine(30, "乱写")
        T.shutil.which = lambda x: None
        with self.assertRaises(T.Bad): T.mine(30)

    def test_related_and_read(self):
        self.assertTrue(T.related("投资人 回购", "投资人要我回购")); self.assertFalse(T.related("投资人 回购", "投资人叠层"))
        self.addCleanup(setattr, T, "pdf_text", T.pdf_text); T.pdf_text = lambda u: "证券代码：1证券简称：甲乙能科公告编号：2投资人有权在12个月内要求公司回购股权。"
        ms = int(dt.datetime.now().timestamp() * 1000)
        T.get = lambda *a, **k: json.dumps({"announcements": [{"announcementTime": ms, "announcementTitle": x, "adjunctUrl": "u"} for x in ("甲乙能科：收到立案告知书", "别家：立案")]})
        with tempfile.TemporaryDirectory() as d:
            c, o = quiet(T.read, ["http://static.cninfo.com.cn/finalpage/2026-12-21/1.PDF"], d)
            self.assertEqual(o.count("甲乙能科：收到立案告知书"), 1); self.assertNotIn("别家", o)
            self.assertEqual(c, 0); self.assertIn("12个月", (Path(d) / "1.txt").read_text(encoding="utf-8"))
        with self.assertRaises(T.Bad): T.read(["http://evil.example/a.pdf"], None)

    def test_find(self):
        ms = int(dt.datetime.now().timestamp() * 1000)
        T.get = lambda *a, **k: json.dumps({"announcements": [{"announcementTime": ms, "announcementTitle": "甲进展公告", "adjunctUrl": "x"}]})
        c, o = quiet(T.find, "甲", 720); self.assertEqual(c, 0); self.assertIn("甲进展公告", o)
        T.get = lambda *a, **k: json.dumps({"announcements": None}); self.assertIn("标题里没有", quiet(T.find, "乙", 720)[1])

    def test_heat(self):
        d = dt.date.today()
        T.bili = lambda w: [(9, 1, 1, d, "明日方舟投资人叠层", "a", "u"), (5, 1, 1, d, "投资人要回购怎么办", "b", "u")]
        T.get = lambda url, *a, **k: json.dumps({"result": []}) if "bilibili" in url else json.dumps(["x", ["投资人回购是什么意思"]])
        c, o = quiet(T.heat, ["投资人回购"]); self.assertEqual(c, 0); self.assertNotIn("明日方舟", o); self.assertIn("怎么办", o); self.assertIn("是什么意思", o)
        def boom(*a, **k): raise OSError("断网")
        T.bili = T.get = boom; c, o = quiet(T.heat, ["回购"]); self.assertEqual(c, 1); self.assertIn("取不到", o)
        def half(url, *a, **k):
            if "bilibili" in url: raise OSError("412")
            return json.dumps(["x", ["回购条款大白话解释"]])
        T.get = half; c, o = quiet(T.heat, ["回购"]); self.assertIn("大白话", o); self.assertIn("（B 站）取不到", o)


if __name__ == "__main__":
    unittest.main()
