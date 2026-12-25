# -*- coding: utf-8 -*-
"""GitHub Actions 每日任务：自动搜代理 -> 验活 -> 生成河南联通单播清单。仅用 Python 标准库。"""
import base64
import concurrent.futures
import csv
import os
import re
import time
import urllib.request

TEST_MCAST = "225.1.4.73:1102"
BASE = os.path.dirname(os.path.abspath(__file__))
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"


def fofa_search(cookie):
    """用免费 FOFA Cookie 抓第 1 页河南联通 udpxy 资产，提取 IP:端口。"""
    q = '"udpxy" && region="Henan" && asn="4837" && protocol="http"'
    url = "https://fofa.info/result?qbase64=" + base64.b64encode(q.encode()).decode() + "&page=1&page_size=20"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Cookie": cookie})
        with OPENER.open(req, timeout=20) as r:
            html = r.read(1024 * 1024).decode("utf-8", "ignore")
        found = set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d{2,5}\b", html))
        print(f"FOFA 搜索到 {len(found)} 个候选 IP:端口")
        return sorted(found)
    except Exception as e:
        print(f"FOFA 搜索跳过：{type(e).__name__}: {str(e)[:80]}")
        return []


def check(host_port):
    url = f"http://{host_port}/udp/{TEST_MCAST}"
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with OPENER.open(req, timeout=6) as r:
            b = r.read(32768)
        ok = len(b) > 10000 and b[0] == 0x47
        return (host_port, ok, round(time.time() - t0, 2))
    except Exception:
        return (host_port, False, 99.0)


def find_csv():
    """自动定位频道表，兼容中文名/英文名/任意含'组播地址'列的 CSV。"""
    for name in ("河南联通组播.csv", "Henan Unicom Multicast.csv"):
        p = os.path.join(BASE, name)
        if os.path.exists(p):
            return p
    for name in sorted(os.listdir(BASE)):
        if name.lower().endswith(".csv"):
            p = os.path.join(BASE, name)
            try:
                with open(p, encoding="utf-8-sig") as f:
                    header = f.readline()
                if "组播地址" in header:
                    return p
            except OSError:
                continue
    return None


def main():
    hosts = set()
    hp_file = os.path.join(BASE, "hosts.txt")
    if os.path.exists(hp_file):
        for line in open(hp_file, encoding="utf-8"):
            s = line.strip()
            if s and not s.startswith("#"):
                hosts.add(s.split("://")[-1].rstrip("/"))
    cookie = os.getenv("FOFA_COOKIE", "").strip()
    if cookie:
        hosts.update(fofa_search(cookie))
    hosts = sorted(hosts)
    print(f"待验代理 {len(hosts)} 个，试金石 {TEST_MCAST}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(check, hosts))
    good = sorted([r for r in results if r[1]], key=lambda x: x[2])
    print(f"实测可用 {len(good)}/{len(hosts)} 个")
    for hp, _, sec in good:
        print(f"  {hp:30} {sec}s")

    with open(os.path.join(BASE, "found_hosts.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(hosts)) + "\n")
    with open(os.path.join(BASE, "proxies.txt"), "w", encoding="utf-8") as f:
        f.write("# 实测可用组播头，按 CCTV-1 起播延迟排序\n")
        for hp, _, _ in good:
            f.write(hp + "\n")

    if not good:
        print("无可用代理，保留上一版 live.m3u 不覆盖")
        return

    csv_path = find_csv()
    if not csv_path:
        print("缺少频道表 CSV（需含 组播地址 列），仅输出 proxies.txt")
        return
    print(f"频道表：{os.path.basename(csv_path)}")
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    proxies = [hp for hp, _, _ in good]
    out = os.path.join(BASE, "live.m3u")
    with open(out, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        f.write(f"# 河南联通组播单播清单 · GitHub Actions 自动更新 {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}\n")
        for r in rows:
            mcast = r["组播地址"].replace("rtp://", "")
            f.write(f'#EXTINF:-1 group-title="{r["分组"]}",{r["频道名"]}\n')
            for hp in proxies[:2]:
                f.write(f"http://{hp}/udp/{mcast}\n")
    print(f"已生成 live.m3u：{len(rows)} 个频道，每频道最多 2 条备线")


if __name__ == "__main__":
    main()
