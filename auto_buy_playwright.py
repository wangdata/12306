#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
12306 自动购票脚本（基于 Playwright 浏览器自动化）

能力说明：
1. 打开 12306 车票查询页面。
2. 首次运行需要手动扫码登录，登录后脚本会自动轮询余票。
3. 指定车次 + 指定席别有票后，自动点击“预订”。
4. 可选自动选择乘车人并提交订单（默认仅点击“预订”）。

注意：
- 12306 页面结构会变化，若选择器失效请根据页面微调。
- 自动化行为请遵守 12306 规则，避免高频请求。
"""

import argparse
import sys
import time
from dataclasses import dataclass
from typing import Optional

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


SEAT_LABELS = {
    "ze": "二等座",
    "zy": "一等座",
    "swz": "商务座",
    "yz": "硬座",
    "yw": "硬卧",
    "rz": "软座",
    "rw": "软卧",
    "wz": "无座",
}


@dataclass
class Config:
    date: str
    from_city: str
    to_city: str
    train_code: str
    seat: str
    interval: int
    headless: bool
    auto_submit: bool
    passenger: Optional[str]


class TicketBuyer:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def run(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.cfg.headless)
            context = browser.new_context(locale="zh-CN")
            page = context.new_page()

            print("[1/4] 打开 12306...")
            page.goto("https://kyfw.12306.cn/otn/leftTicket/init", wait_until="domcontentloaded")

            print("[2/4] 请先登录（可扫码），登录成功后按回车继续...")
            input()

            self._fill_query_form(page)
            print("[3/4] 开始轮询余票...")
            self._poll_and_book(page)

            print("[4/4] 流程结束，浏览器保留 15 秒便于检查。")
            time.sleep(15)
            context.close()
            browser.close()

    def _fill_query_form(self, page):
        page.fill("#fromStationText", self.cfg.from_city)
        page.keyboard.press("Enter")
        page.fill("#toStationText", self.cfg.to_city)
        page.keyboard.press("Enter")

        page.fill("#train_date", self.cfg.date)

    def _poll_and_book(self, page):
        seat_name = SEAT_LABELS[self.cfg.seat]
        while True:
            page.click("#query_ticket")
            try:
                page.wait_for_selector("#queryLeftTable tr", timeout=10000)
            except PlaywrightTimeoutError:
                print("查询超时，稍后重试...")
                time.sleep(self.cfg.interval)
                continue

            success = self._try_book_once(page, seat_name)
            if success:
                return

            print(f"暂无可用席位，{self.cfg.interval}s 后重试...")
            time.sleep(self.cfg.interval)

    def _try_book_once(self, page, seat_name: str) -> bool:
        rows = page.locator("#queryLeftTable tr")
        count = rows.count()

        for i in range(count):
            row = rows.nth(i)
            row_text = row.inner_text().replace("\n", " ").strip()
            if not row_text or self.cfg.train_code not in row_text:
                continue

            if seat_name not in row_text:
                continue

            if any(flag in row_text for flag in ["无", "--", "候补"]):
                continue

            book_btn = row.locator("a.btn72")
            if book_btn.count() == 0:
                continue

            print(f"检测到车次 {self.cfg.train_code} {seat_name} 可购，正在点击预订...")
            book_btn.first.click()

            if self.cfg.auto_submit:
                return self._submit_order(page)
            return True

        return False

    def _submit_order(self, page) -> bool:
        try:
            page.wait_for_url("**/confirmPassenger/initDc", timeout=15000)
        except PlaywrightTimeoutError:
            print("未进入确认订单页，可能被风控或未登录。")
            return False

        if self.cfg.passenger:
            passenger = page.get_by_text(self.cfg.passenger, exact=False)
            if passenger.count() > 0:
                passenger.first.click()
            else:
                print(f"未找到乘车人：{self.cfg.passenger}")
                return False

        page.click("#submitOrder_id")
        print("已点击提交订单按钮。")

        try:
            page.click("#qr_submit_id", timeout=8000)
            print("已点击确认下单按钮。")
        except PlaywrightTimeoutError:
            print("未出现确认按钮，请手动检查是否需要短信验证。")

        return True


def parse_args(argv):
    parser = argparse.ArgumentParser(description="12306 自动购票脚本（Playwright）")
    parser.add_argument("--date", required=True, help="出发日期，格式：YYYY-MM-DD")
    parser.add_argument("--from", dest="from_city", required=True, help="出发站中文名")
    parser.add_argument("--to", dest="to_city", required=True, help="到达站中文名")
    parser.add_argument("--train", dest="train_code", required=True, help="目标车次，如 G101")
    parser.add_argument("--seat", required=True, choices=sorted(SEAT_LABELS.keys()), help="席别: ze/zy/swz/yz/yw/rz/rw/wz")
    parser.add_argument("--interval", type=int, default=5, help="轮询间隔秒数，默认 5")
    parser.add_argument("--headless", action="store_true", help="无界面模式")
    parser.add_argument("--auto-submit", action="store_true", help="检测到可订后自动提交订单")
    parser.add_argument("--passenger", help="自动提交时选择的乘车人姓名")

    args = parser.parse_args(argv)
    return Config(
        date=args.date,
        from_city=args.from_city,
        to_city=args.to_city,
        train_code=args.train_code,
        seat=args.seat,
        interval=max(args.interval, 2),
        headless=args.headless,
        auto_submit=args.auto_submit,
        passenger=args.passenger,
    )


def main(argv=None):
    cfg = parse_args(argv if argv is not None else sys.argv[1:])
    buyer = TicketBuyer(cfg)
    buyer.run()


if __name__ == "__main__":
    main()
