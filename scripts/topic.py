#!/usr/bin/env python3
"""PE/VC 选题取材。只读公开网页，只列标题和链接，不替人判断好坏。只用 Python 标准库。
  radar [--days 14]        巨潮公告、最高法：最近有哪些和融资条款有关的新东西
  mine [--days 30] [--only 回购]  把这些公告的正文读一遍，按条款摘出原句（要装 pdftotext）
  read 链接 [链接 ...] [--out 目录]  读指定的公告，多摘几句，全文存成 txt
  find 词 [--days 720]      按标题查公告，追同一件事的前几份：公司简称，或简称紧跟一个词
  hook 文件 [文件 ...] [--ledger 台账.csv]  拿 mine、radar 存下的输出，对老问题库，看哪个老问题有了新材料
  heat 词 [词 ...]          B 站播放、B 站和百度搜索联想：有没有人关心、别人怎么讲
  ledger list|add 台账.csv  近 8 周做过什么；add 要 --pitch，来自老问题库的加 --old PV-01
  check 选题.md            查字数、红线词、有没有原文链接
  due [--done 资料名]       哪些资料到期该更新；更新完记成今天
退出码：0 正常；1 有来源取不到、check 没过，或有资料到期；2 没查成（参数、文件）
"""
import argparse, csv, datetime as dt, html, http.cookiejar, json, re, shutil, subprocess, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
TODAY = dt.date.today()
CST = dt.timezone(dt.timedelta(hours=8))


class Bad(Exception):
    pass


def get(url, opener=None, enc="utf-8"):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with (opener.open if opener else urllib.request.urlopen)(req, timeout=25) as r:
        return r.read().decode(enc, "ignore")


def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x or ""))).strip()


# ---------- 雷达 ----------
# 只查标题：巨潮的全文检索不能按日期筛，排序也不可靠（2026-12-27 实测）
CNINFO = {"有人打起来了（回购、业绩补偿）": ["回购权利", "股权回购 诉讼", "股权回购 仲裁", "股权回购 进展", "参股公司 回购", "回购 判决",
                                 "业绩补偿 诉讼", "业绩补偿 仲裁", "业绩承诺 诉讼", "业绩承诺 仲裁", "业绩补偿 判决", "对赌"],
          "刚做的融资和放弃权利（条款常写在正文里）": ["增资扩股 投资者", "放弃优先认购权", "放弃优先购买权", "增资 股东协议"]}
NOISE = re.compile("激励|限制性股票|注销|回购股份|股份回购|债券|质押|核查意见|法律意见|独立财务|向特定对象|基金份额|前十大")
COURT = {"最高法 司法解释": "https://www.court.gov.cn/fabu/gengduo/16.html",
         "最高法 典型案例": "https://www.court.gov.cn/zixun/gengduo/104.html",
         "最高法 新闻（含法答网）": "https://www.court.gov.cn/zixun/gengduo/24.html",
         "最高法 要闻（含年度报告）": "https://www.court.gov.cn/zixun/gengduo/23.html"}
LAW = re.compile("公司|股权|股东|金融|商事|投资|仲裁|破产|法答网|民营|企业|证券|合同|执行|担保|基金")


def cninfo(word, since):
    q = dict(searchkey=word, sdate=since.isoformat(), edate=TODAY.isoformat(), isfulltext="false",
             sortName="pubdate", sortType="desc", pageNum=1, pageSize=30)
    j = json.loads(get("http://www.cninfo.com.cn/new/fulltextSearch/full?" + urllib.parse.urlencode(q)))
    if "announcements" not in j:
        raise ValueError("返回的内容认不出来")
    return [(dt.datetime.fromtimestamp(x["announcementTime"] / 1000, CST).date(), clean(x["announcementTitle"]),
             "http://static.cninfo.com.cn/" + x["adjunctUrl"]) for x in j["announcements"] or []]


def court(url, since):
    page, rows = get(url), []
    for li in re.findall(r"<li[^>]*>(.*?)</li>", page, re.S):
        a = re.search(r'<a[^>]+href="(/[^"]*xiangqing/\d+\.html)"[^>]*>(.*?)</a>', li, re.S)
        d = re.search(r"20\d\d-\d\d-\d\d", li)
        if a and d:
            rows.append((dt.date.fromisoformat(d[0]), clean(a[2]), "https://www.court.gov.cn" + a[1]))
    if not rows:
        raise ValueError("页面里一条都没认出来，可能改版或被拦")
    return rows


def attempt(f, *a):
    for i in range(2):
        try:
            return f(*a), None
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:80]}"
    return [], err


def radar(days):
    since, failed = TODAY - dt.timedelta(days=days), False
    print(f"# {since} 至 {TODAY}｜只有标题，还没读正文；当选题前先打开原文")
    with ThreadPoolExecutor(5) as ex:
        cn = {g: [(w, ex.submit(attempt, cninfo, w, since)) for w in ws] for g, ws in CNINFO.items()}
        co = {n: ex.submit(attempt, court, u, since) for n, u in COURT.items()}
        for g, jobs in cn.items():
            seen, errs, drop = {}, [], 0
            for w, j in jobs:
                rows, err = j.result()
                if err:
                    errs.append(f"「{w}」{err}")
                for d, t, u in rows:
                    if NOISE.search(t):
                        drop += 1
                    elif d >= since:
                        seen[u] = (d, t)
            print(f"\n## 巨潮公告 · {g}")
            top = sorted(seen.items(), key=lambda x: x[1][0], reverse=True)
            for u, (d, t) in top[:60]:
                print(f"- {d}｜{t}｜{u}")
            if len(top) > 60:
                print(f"- 还有 {len(top) - 60} 条更早的没列")
            if not top and not errs:
                print("- 这段时间标题里没有")
            if drop:
                print(f"- 另有 {drop} 条股权激励、股份回购之类的，已略过")
            for e in errs:
                failed = True
                print(f"- 取不到：{e}。别当作没有消息")
        for n, j in co.items():
            rows, err = j.result()
            print(f"\n## {n}")
            if err:
                failed = True
                print(f"- 取不到：{err}。请打开 {COURT[n]} 看，别当作没有消息")
                continue
            new = [r for r in rows if r[0] >= since]
            hit = [r for r in new if LAW.search(r[1]) or "司法解释" in n]
            for d, t, u in hit:
                print(f"- {d}｜{t}｜{u}")
            if len(new) > len(hit) or not hit:
                print(f"- 其余 {len(new) - len(hit)} 条标题和公司、投资无关，没列")
            if min(r[0] for r in rows) > since:
                print(f"- 没取全：这一页最早只到 {min(r[0] for r in rows)}，更早的打开 {COURT[n]} 往后翻")
    return 1 if failed else 0


# ---------- 挖原句 ----------
CLAUSES = {"回购": r"回购(义务|事件|权利|价款|价格|触发|条件)|要求[^。；]{0,40}回购|回购[^。；]{0,20}(股权|股份)",
           "业绩补偿": r"业绩(承诺|补偿|目标)[^。；]{0,60}(补偿|未达|低于|不足)|补偿款",
           "清算优先": r"优先清算|清算优先|清算事件",
           "反稀释": r"反稀释|反摊薄",
           "领售": r"领售|强制随售|拖售|强制出售",
           "共同出售": r"共同出售|随售权",
           "否决权": r"一票否决|(投资人|投资方)[^。；]{0,20}(董事|书面)[^。；]{0,12}同意",
           "最优惠": r"最优惠|最惠",
           "控制权": r"表决权[^。；]{0,30}(\d+%|委托|调整|过半)|改组[^。；]{0,10}董事会|(多数|过半数)[^。；]{0,8}董事",
           "个人担责": r"(创始人|实际控制人|控股股东|被告|自然人)[^。；]{0,30}(连带|共同给付|个人财产|承担赔偿)",
           "到期日": r"20\d\d年\d+月\d+日(之)?前[^。；]{0,20}(上市|IPO|出售|融资)"}
BOILER = re.compile("巨潮资讯网|上海证券交易所网站|本公告内容|信息披露的内容|虚假记载|董事会全体|个别及连带|集中竞价|激励计划")


def pdf_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(30_000_000)
    p = subprocess.run(["pdftotext", "-q", "-", "-"], input=data, capture_output=True, timeout=30)
    text = re.sub(r"\s+", "", p.stdout.decode("utf-8", "ignore"))
    if len(text) < 200:
        raise ValueError("读不出文字，可能是扫描件")
    return text


def excerpts(text, per=2):
    """每类条款最多摘 per 句。优先摘写了数字、期限的整句，只列权利名字的排后面"""
    out, used, sents = {}, {}, [s for s in re.split(r"(?<=[。；])", text) if not BOILER.search(s)]
    for name, pat in CLAUSES.items():
        hit = []
        for s in sents:
            m = re.search(pat, s)
            if m:
                a, b = max(0, m.start() - 70), min(len(s), m.end() + 110)
                x = ("…" if a else "") + s[a:b] + ("…" if b < len(s) else "")
                score = len(re.findall(r"\d+(?:\.\d+)?(?:%|万|亿|个?月|年|倍|日)|有权|应当|未能|低于", x))
                hit.append((-score, len(hit), x, s[:60]))
        got = []
        for _, _, x, key in sorted(hit):
            if len(got) == per:
                break
            if key in used:  # 同一句已经摘过，只补一个类名
                if name not in used[key]:
                    used[key].append(name)
                continue
            used[key] = [name]
            got.append((key, x))
        if got:
            out[name] = got
        elif hit:
            out[name] = []
    return {k: [("＋".join(used[key]), x) for key, x in v] for k, v in out.items()}


def need_pdf():
    if not shutil.which("pdftotext"):
        raise Bad("没装 pdftotext（poppler）。改用 radar 列标题，再把 PDF 下载下来逐份打开读")


def mine(days, only=None):
    need_pdf()
    if only and only not in CLAUSES:
        raise Bad("--only 写这几个之一：" + "、".join(CLAUSES))
    since, failed, docs = TODAY - dt.timedelta(days=days), False, {}
    with ThreadPoolExecutor(4) as ex:
        words = sum(CNINFO.values(), [])
        for w, (rows, err) in zip(words, ex.map(lambda w: attempt(cninfo, w, since), words)):
            if err:
                failed = True
                print(f"- 「{w}」取不到：{err}")
            docs.update({u: (d, t) for d, t, u in rows if d >= since and not NOISE.search(t)})
        order = sorted(docs, key=lambda u: docs[u][0], reverse=True)
        keep, count, bad = order[:80], {}, []
        print(f"# {since} 至 {TODAY}｜找到 {len(order)} 份，读了 {len(keep)} 份正文。句子是程序摘的，会断句、会摘错，用之前打开原文看上下文")
        for u, (text, err) in zip(keep, ex.map(lambda u: attempt(pdf_text, u), keep)):
            d, t = docs[u]
            if err:
                bad.append(f"{t}｜{err}｜{u}")
                continue
            got = excerpts(text)
            for k in got:
                count[k] = count.get(k, 0) + 1
            rows = [(k, x) for v in got.values() for k, x in v if not only or only in k.split("＋")]
            if rows:
                print(f"\n## {d}｜{t}\n{u}")
                for k, x in rows:
                    print(f"- {k}：{x}")
    print("\n# 小计：" + ("、".join(f"{k} {n} 份" for k, n in sorted(count.items(), key=lambda x: -x[1])) or "没摘到"))
    print("这是按标题搜到的上市公司公告，不代表市场；要当数字讲，先逐份回原文数过")
    for b in bad:
        failed = True
        print("- 没读成：" + b)
    return 1 if failed else 0


RISK = ("立案", "处罚", "异常波动", "问询", "更正", "终止", "风险提示", "重整")


def risks(name):
    """这家公司近 90 天有没有立案、处罚、股价异动这类公告。返回 (行, 没查成的词)"""
    since, rows, miss = TODAY - dt.timedelta(days=90), set(), []
    with ThreadPoolExecutor(4) as ex:
        for w, (got, err) in zip(RISK, ex.map(lambda w: attempt(cninfo, name + w, since), RISK)):
            if err:
                miss.append(w)
            rows.update(r for r in got if r[0] >= since and name in r[1] and w in r[1])
    return sorted(rows, reverse=True), miss


def read(urls, out):
    need_pdf()
    failed, names = False, []
    folder = Path(out) if out else None
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    for u in urls:
        if not re.match(r"https?://static\.cninfo\.com\.cn/\S+\.pdf$", u, re.I):
            raise Bad(f"只读巨潮公告的 PDF 链接：{u}")
    with ThreadPoolExecutor(4) as ex:
        for u, (text, err) in zip(urls, ex.map(lambda u: attempt(pdf_text, u), urls)):
            print(f"\n## {u}")
            if err:
                failed = True
                print(f"- 没读成：{err}")
                continue
            if folder:
                f = folder / (re.sub(r"\W", "_", u.rsplit("/", 1)[1][:-4]) + ".txt")
                f.write_text(re.sub(r"(?<=[。；])", "\n", text), encoding="utf-8")
                print(f"全文 {len(text)} 字：{f}")
            for v in excerpts(text, 6).values():
                for k, x in v:
                    print(f"- {k}：{x}")
            m = re.search(r"证券简称[：:]?([*A-Za-z\u4e00-\u9fff]{2,8}?)(?=公告|编号|证券|股票|债券|转债)", text[:400])
            if m and m[1] not in names:
                names.append(m[1])
            elif not m:
                print("- 没认出公司简称，自己用 find 查一遍立案、处罚、异常波动")
    for n in names:
        rows, miss = risks(n)
        print(f"\n# {n} 近 90 天的风险公告（立案、处罚、异动、问询、更正、终止、重整）")
        for d, t, u in rows:
            print(f"- {d}｜{t}｜{u}")
        if miss:
            failed = True
            print("- 没查成：" + "、".join(miss))
        elif not rows:
            print("- 标题里没有；非上市的那家公司要另外联网查")
    return 1 if failed else 0


def find(word, days):
    rows, err = attempt(cninfo, word, TODAY - dt.timedelta(days=days))
    if err:
        print(f"取不到：{err}")
        return 1
    for d, t, u in sorted(set(rows), reverse=True):
        print(f"- {d}｜{t}｜{u}")
    if not rows:
        print("标题里没有。词写短一点：公司简称，或简称加一个词")
    return 0


# ---------- 老问题库：新材料碰上了哪个老问题 ----------
BANK = Path(__file__).resolve().parent.parent / "references" / "evergreen.json"
ABSOLUTE = re.compile("首个|首次(?!公开)|第一[个家次]|唯一|没有?人|从来没|从未|史上|一[家个例]都没|全都|所有(?!权|人|者)")


# ---------- 资料更新表 ----------
UPDATE = BANK.with_name("update.md")
DUE_ROW = re.compile(r"(?m)^\| ([^|\n]+?) \| (20\d\d-\d\d-\d\d) \| (\d+) \| (.+) \|$")


def overdue():
    """返回 [(资料, 上次核对, 过了几天, 几天一次, 怎么更新)]，只列到期的"""
    out = []
    for name, day, every, how in DUE_ROW.findall(UPDATE.read_text(encoding="utf-8")):
        age = (dt.date.today() - dt.date.fromisoformat(day)).days
        if age >= int(every):
            out.append((name, day, age, int(every), how))
    return out


def due(done):
    text = UPDATE.read_text(encoding="utf-8")
    names = [r[0] for r in DUE_ROW.findall(text)]
    if not names:
        print("没查成：更新表里一行都没认出来")
        return 2
    if done:
        if done not in names:
            print("没查成：表里没有这一项。可以写：" + "、".join(names))
            return 2
        UPDATE.write_text(re.sub(rf"(?m)^(\| {re.escape(done)} \| )20\d\d-\d\d-\d\d", rf"\g<1>{dt.date.today()}", text), encoding="utf-8")
        print(f"已记：{done}，{dt.date.today()} 核对过")
        return 0
    rows = overdue()
    for name, day, age, every, how in rows:
        print(f"- 到期｜{name}：上次 {day}，过了 {age} 天（{every} 天一次）。更新办法：{how}")
    print(f"{len(names)} 样资料，{len(rows)} 样到期")
    return 1 if rows else 0


def materials(text):
    """把取材命令的输出拆成 [(材料名, 一行原文)]。「## 日期｜标题」管它下面的行，「- 日期｜标题｜链接」自成一份"""
    name, out = "", []
    for l in text.splitlines():
        own = re.match(r"- (20\d\d-\d\d-\d\d｜[^｜]+)", l)
        if l.startswith("## "):
            name = l[3:].strip() if re.match(r"## 20\d\d-", l) else ""
        elif l.startswith("- ") and not re.match("- (取不到|没取全|没读成|没查成|另有|其余|还有)", l):
            body = l[2:].split("｜http")[0].strip()
            if name and not own:  # 去掉 mine 加的条款分类名，只对公告原文
                body = re.sub(r"^[\w＋]{2,30}：", "", body)
            out.append((own[1] if own else name or body, body))
    return out


def match_bank(text, bank):
    """返回 [(老问题, {材料名: 命中处的上下文})]，碰上的材料少的在前：人人都有的条款不稀奇"""
    rows, res = materials(text), []
    for x in bank["items"]:
        pat, got = re.compile("|".join(x["hooks"]), re.I), {}
        for name, l in rows:
            m = pat.search(l)
            if m and name not in got:
                got[name] = l[max(0, m.start() - 30):m.end() + 50]
        res.append((x, got))
    return sorted(res, key=lambda r: (not r[1], len(r[1])))


def hook(files, done, where):
    """done(编号) 返回做过的记录或空"""
    bank, text = json.loads(BANK.read_text(encoding="utf-8")), "\n".join(Path(f).read_text(encoding="utf-8-sig") for f in files)
    if not materials(text):
        print("没查成：文件里一条材料都没有，先存好取材命令的输出")
        return 2
    res = match_bank(text, bank)
    print("# 老问题碰上的新材料｜按字样对的，会误报；打开原文，看它是不是真给了新答案")
    for x, got in res:
        if not got:
            continue
        print(f"\n## {x['id']} · {x['who']}｜{x['q']}")
        print("- 有人这么搜：" + ("、".join(f"「{s}」" for s in x["said"]) or "没查到"))
        print(f"- 方向：{x['angle']}｜{where[1]}：{x[where[0]]}")
        if done(x["id"]):
            print(f"- 做过：{done(x['id'])}。没有新答案就别重做")
        print(f"- 碰上 {len(got)} 份：")
        for name, l in list(got.items())[:3]:
            print(f"  - {name[:150]}" + ("" if l.strip() in name else f"：…{l}…"))
    cold = [f"{x['id']} {x['q']}" + ("（做过）" if done(x["id"]) else "") for x, got in res if not got]
    print("\n# 这次没碰上的：" + ("；".join(cold) or "无"))
    if re.search("(?m)^- (取不到|没取全|没读成|没查成)|」取不到", text):
        print("# 注意：取材时有来源没取全，没碰上不等于没有新消息")
    if overdue():
        print("# 注意：有资料到期没更新：" + "、".join(r[0] for r in overdue()) + "。先跑 due")
    return 0


# ---------- 热度 ----------
def bili_opener():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [("User-Agent", UA)]
    f = json.loads(get("https://api.bilibili.com/x/frontend/finger/spi", op))["data"]
    return op, f"buvid3={f['b_3']}; buvid4={urllib.parse.quote(f['b_4'])}"


def bili(word):
    op, ck = bili_opener()
    url = "https://api.bilibili.com/x/web-interface/search/type?" + urllib.parse.urlencode(
        dict(search_type="video", keyword=word, order="totalrank", page=1))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/", "Cookie": ck})
    with op.open(req, timeout=25) as r:
        j = json.loads(r.read())
    if j.get("code") != 0:
        raise ValueError(f"B 站返回 {j.get('code')}")
    out = []
    for x in j["data"].get("result") or []:
        if x.get("pubdate"):
            n = lambda k: int(x[k]) if str(x.get(k)).isdigit() else 0
            out.append((n("play"), n("favorites"), n("review"), dt.datetime.fromtimestamp(x["pubdate"], CST).date(), clean(x["title"]), x["author"], x["arcurl"]))
    return sorted(out, reverse=True)


def suggest_bili(word):
    b = json.loads(get("https://s.search.bilibili.com/main/suggest?term=" + urllib.parse.quote(word)))["result"]
    return [x["value"] for x in b.get("tag", [])] if isinstance(b, dict) else []


def suggest_baidu(word):
    return json.loads(get(f"https://suggestion.baidu.com/su?wd={urllib.parse.quote(word)}&action=opensearch", enc="gbk"))[1]


def related(word, title):
    """标题要含这个词一大半的两字组合；搜「投资人回购」会搜出一堆游戏视频"""
    t = title.lower()
    if len(word.split()) > 1:  # 用空格隔开的，每个词都要有
        return all(x in t for x in word.lower().split())
    w = word.strip().lower()
    g = [w[i:i + 2] for i in range(len(w) - 1)] or [w]
    return sum(x in t for x in g) * 2 > len(g)


def heat(words):
    failed = False
    print("# 播放只说明有人看，不说明讲得对，也不说明看的人是创始人。同名不同义的（主播对赌、股份回购）自己剔掉")
    with ThreadPoolExecutor(3) as ex:
        jobs = [(w, ex.submit(attempt, bili, w),
                 (("B 站", ex.submit(attempt, suggest_bili, w)), ("百度", ex.submit(attempt, suggest_baidu, w)))) for w in words]
        for w, v, s in jobs:
            print(f"\n## {w}")
            rows, err = v.result()
            keep = [r for r in rows if related(w, r[4])]
            for p, f, c, d, t, a, u in keep[:8]:
                print(f"- 播放 {p}｜收藏 {f}｜评论 {c}｜{d}｜{t}｜{a}｜{u}")
            if len(rows) > len(keep):
                print(f"- 另有 {len(rows) - len(keep)} 条标题对不上，已略过" + ("" if keep else "；换个说法，或用空格隔开，如「投资人 回购」"))
            if err or not rows:
                failed = failed or bool(err)
                print(f"- B 站取不到：{err}" if err else "- B 站没搜到")
            for site, j in s:
                sug, err = j.result()
                failed = failed or bool(err)
                print(f"- 大家在搜（{site}）" + (f"取不到：{err}" if err else "：" + ("、".join(sug) or "无")))
    return 1 if failed else 0


# ---------- 台账（和 pevc-video-lite 的选题台账同一种格式）----------
def ledger_rows(p):
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if rows and not {"date", "pitch"} <= set(rows[0]):
        raise Bad(f"{p} 的表头要是 date,pitch")
    return rows


def ledger(action, path, pitch, weeks=8, old=None):
    p = Path(path)
    rows = ledger_rows(p)
    if action == "list":
        n = 0
        for r in rows:
            try:
                age = (TODAY - dt.date.fromisoformat(r["date"])).days
            except (TypeError, ValueError):
                print(f"日期读不懂：{r['date']}｜{r['pitch']}")
                continue
            if age <= weeks * 7:
                n += 1
                print(f"{r['date']}｜{r['pitch']}")
        print(f"近 {weeks} 周 {n} 条" + ("" if p.exists() else "（台账还不存在）"))
        return 0
    if not (pitch or "").strip():
        raise Bad("add 要写 --pitch")
    if old:  # 编号写进同一格，表头不变，pevc-video-lite 照样能读
        if old not in {x["id"] for x in json.loads(BANK.read_text(encoding="utf-8"))["items"]}:
            raise Bad(f"老问题库里没有 {old}")
        pitch = f"{pitch}（{old}）"
    if any(r["pitch"] == pitch and r["date"] == TODAY.isoformat() for r in rows):
        print("今天已经记过这条")
        return 0
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists() or not p.stat().st_size
    if not new and not p.read_bytes().endswith(b"\n"):
        with open(p, "ab") as f:
            f.write(b"\n")
    with open(p, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "pitch"])
        w.writerow([TODAY.isoformat(), pitch])
    print(f"已记入：{TODAY}｜{pitch}")
    return 0


# ---------- 检查 ----------
RED = {"身份": r"我(们)?(刚)?(经手|代理|办过|做过)|我(们)?的客户|(?<!基)本所(?!有|谓)|我们(律)?所(?!有|说|谓)|作为(一名)?(执业)?律师",
       "绝对化、承诺": r"(?<!不)一定(?!程度|要看|的)|必然|肯定能|百分之?百|稳赚|包赢|稳了|史上最",
       "吓人": r"完了|废了|血本无归|跑不掉|震惊|必看|倾家荡产",
       "内幕": r"内幕|内部消息|独家|听说",
       "导流": r"加微信|私信|领(取)?(资料|模板)|扣1|关注我",
       "教步骤": r"教你|手把手|怎么(搭|绕|避税|代持|转移)",
       "评投资价值": r"值得投|回报[^，。]{0,3}倍|千万别投"}
FIELDS = ["谁在问", "主推句", "标题", "原文", "原话", "律师多讲什么", "看完改什么", "最弱的地方", "红线"]


def check(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"读不了 {path}：{e}")
    cards = re.split(r"(?m)^## +(?=选题)", text)[1:]
    bad, look = [], []
    if not cards:
        raise Bad("没找到「## 选题…」开头的卡片")
    for k in ("推荐", "没查到、取不到的"):
        if not re.search(rf"(?m)^{k}[：:][ \t]*\S", text.split("\n## ")[0]):
            bad.append(f"开头：缺「{k}」")
    for c in cards:
        name = c.split("\n", 1)[0].strip()[:20]
        val = {}
        for k in FIELDS:
            m = re.search(rf"(?m)^[-* ]*\**{k}\**[：:]\**[ \t]*(.+)$", c)
            if not m:
                bad.append(f"{name}：缺「{k}」")
            else:
                val[k] = m[1].strip()
        size = lambda s: len(re.sub(r"\s", "", s))
        if size(val.get("主推句", "")) > 25:
            bad.append(f"{name}：主推句 {size(val['主推句'])} 字，最多 25")
        titles = [t.strip() for t in re.split(r"[/／]", val.get("标题", "")) if t.strip()]
        bad += [f"{name}：标题「{t}」{size(t)} 字，最多 26" for t in titles if size(t) > 26]
        src = val.get("原文", "")
        if src and "http" not in src and "没有公开原文" not in src:
            bad.append(f"{name}：「原文」要有链接，没有就写「没有公开原文」")
        if "http" in src and not re.search("已读|未读|读了条款段", src):
            bad.append(f"{name}：「原文」要写已读、读了条款段，还是未读")
        for line in [val.get("主推句", "")] + titles:
            for kind, pat in RED.items():
                m = re.search(pat, line)
                if m:
                    bad.append(f"{name}：「{line}」有{kind}的说法「{m[0]}」")
        said = "".join([val.get("主推句", ""), *titles, val.get("律师多讲什么", "")])
        full = ABSOLUTE.findall(said)
        if full:
            look.append(f"{name}：有「{'、'.join(dict.fromkeys(full))}」这种说满的话，专门找一次反例再留")
        m = re.search(r"\d+(\.\d+)?[%％]|[一二三四五六七八九\d]成(?!熟|立|员|本|为|交)|多数|大部分", said)
        if m:
            look.append(f"{name}：「{m[0]}」要写清是谁里面的多少")
    for b in bad:
        print("- " + b)
    for b in look:
        print("- 看一眼 " + b)
    print(f"{len(cards)} 张卡，{len(bad)} 处要改，{len(look)} 处看一眼。只查得出字面，讲得对不对、会不会认出客户要人看。")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("radar"); a.add_argument("--days", type=int, default=14)
    a = sub.add_parser("mine"); a.add_argument("--days", type=int, default=30); a.add_argument("--only")
    a = sub.add_parser("read"); a.add_argument("urls", nargs="+"); a.add_argument("--out")
    a = sub.add_parser("find"); a.add_argument("word"); a.add_argument("--days", type=int, default=720)
    a = sub.add_parser("hook"); a.add_argument("files", nargs="+"); a.add_argument("--ledger")
    a = sub.add_parser("heat"); a.add_argument("words", nargs="+")
    a = sub.add_parser("ledger"); a.add_argument("action", choices=["list", "add"]); a.add_argument("file"); a.add_argument("--pitch"); a.add_argument("--old")
    a = sub.add_parser("due"); a.add_argument("--done")
    a = sub.add_parser("check"); a.add_argument("file")
    x = ap.parse_args()
    if x.cmd in ("radar", "mine"):
        if not 1 <= x.days <= 180:
            raise Bad("--days 写 1 到 180")
        return radar(x.days) if x.cmd == "radar" else mine(x.days, x.only)
    if x.cmd == "find":
        return find(x.word, x.days)
    if x.cmd == "read":
        return read(x.urls, x.out)
    if x.cmd == "due":
        return due(x.done)
    if x.cmd == "hook":
        rows = ledger_rows(Path(x.ledger)) if x.ledger else []
        code = hook(x.files, lambda i: "；".join(f"{r['date']}「{r['pitch']}」" for r in rows if i in (r["pitch"] or "")), ("clause", "翻协议哪里"))
        if not x.ledger and not code:
            print("# 没给台账，没查哪些做过")
        return code
    if x.cmd == "heat":
        return heat(x.words)
    if x.cmd == "ledger":
        return ledger(x.action, x.file, x.pitch, old=x.old)
    return check(x.file)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Bad, OSError, UnicodeDecodeError, csv.Error) as e:
        print(f"没查成：{e}", file=sys.stderr)
        sys.exit(2)
