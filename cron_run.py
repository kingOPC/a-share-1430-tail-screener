#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A股 14:30 尾盘战法 - 交易日定时自动执行与企业微信推送脚本
"""

import os
import sys
import datetime
import argparse
import logging
import tushare as ts
import pandas as pd
from tushare_screener import TushareTailScreener
from wecom_notifier import WeComNotifier

# 日志配置
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tail_screener.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

def is_trade_day(pro, date_str: str) -> bool:
    """利用 Tushare 校验指定日期是否为 A股 开盘交易日（自动过滤休市与法定假期）"""
    try:
        df_cal = pro.trade_cal(exchange="SSE", start_date=date_str, end_date=date_str)
        if not df_cal.empty:
            return int(df_cal["is_open"].iloc[0]) == 1
    except Exception as e:
        logging.warning(f"交易日历检查异常: {e}，默认按周一至周五执行")
        dt = datetime.datetime.strptime(date_str, "%Y%m%d")
        return dt.weekday() < 5
    return False

def main():
    parser = argparse.ArgumentParser(description="14:30 尾盘选股定时推送任务")
    parser.add_argument("--token", default=os.environ.get("TUSHARE_TOKEN", ""), help="Tushare API Token")
    parser.add_argument(
        "--webhook", 
        default=os.environ.get("WECOM_WEBHOOK", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641"), 
        help="企业微信 Webhook"
    )
    parser.add_argument("--min_cap", type=float, default=50.0, help="最小市值(亿元)")
    parser.add_argument("--max_cap", type=float, default=500.0, help="最大市值(亿元)")
    parser.add_argument("--force", action="store_true", help="强制执行(忽略节假日判定)")

    args = parser.parse_args()

    token = args.token.strip()
    webhook = args.webhook.strip()

    if not token:
        logging.error("未提供 Tushare Token，请通过 --token 或环境变量设置")
        sys.exit(1)

    today_str = datetime.datetime.now().strftime("%Y%m%d")
    logging.info(f"========== 开始执行 14:30 尾盘选股任务 ({today_str}) ==========")

    try:
        ts.set_token(token)
        pro = ts.pro_api()

        # 1. 交易日判定（自动过滤周末及法定节假日）
        if not args.force and not is_trade_day(pro, today_str):
            logging.info(f"今天 ({today_str}) 为非交易日（休市/假日），任务自动跳过。")
            sys.exit(0)

        logging.info(f"今天 ({today_str}) 为 A股 交易日，正在执行 8 步策略选股...")

        # 2. 执行选股
        screener = TushareTailScreener(token=token)
        df_res = screener.screen_stocks(
            trade_date=today_str,
            min_cap_billion=args.min_cap,
            max_cap_billion=args.max_cap
        )

        # 3. 企业微信推送
        notifier = WeComNotifier(webhook_url=webhook)
        if df_res is None or df_res.empty:
            logging.info("今日无符合全部 8 项条件的标的，推送【空仓】提醒。")
            push_res = notifier.push_stock_results(today_str, pd.DataFrame())
        else:
            logging.info(f"成功筛选出 {len(df_res)} 只标的，正在推送结果...")
            push_res = notifier.push_stock_results(today_str, df_res)

        if push_res.get("errcode") == 0:
            logging.info("企业微信消息推送成功！")
        else:
            logging.error(f"企业微信推送失败: {push_res.get('errmsg')}")

    except Exception as e:
        logging.exception(f"定时任务执行异常: {e}")

if __name__ == "__main__":
    main()
