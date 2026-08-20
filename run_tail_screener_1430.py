import os
import datetime
import pandas as pd
from realtime_screener import RealtimeTailScreener
from wecom_notifier import WeComNotifier
from db_manager import save_screen_results

DEFAULT_TOKEN = os.environ.get("TUSHARE_TOKEN", "a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4")
DEFAULT_WEBHOOK = os.environ.get("WECOM_WEBHOOK", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641")

def run_tail_task():
    now = datetime.datetime.now()
    today_str = now.strftime('%Y%m%d')
    time_str = now.strftime('%H:%M:%S')
    print(f"\n================ [{now.strftime('%Y-%m-%d %H:%M:%S')}] 触发 14:30 尾盘实时选股 ================")

    screener = RealtimeTailScreener(tushare_token=DEFAULT_TOKEN)

    # 1. 交易日判断
    try:
        cal_df = screener.pro.trade_cal(exchange='SSE', start_date=today_str, end_date=today_str)
        if not cal_df.empty and cal_df.iloc[0]['is_open'] == 0:
            print(f"⏩ 今天 ({today_str}) 为休市日，跳过选股。")
            return
    except Exception as e:
        print(f"交易日历检查跳过: {e}")

    # 2. 执行实时行情策略过滤
    print("⚡ 正在通过腾讯实时行情通道获取盘中实时量价比...")
    df_res, stats = screener.screen_stocks_realtime = screener.screen_realtime_stocks(
        min_cap_billion=50.0,
        max_cap_billion=500.0,
        pct_min=3.0,
        pct_max=5.0,
        turnover_min=5.0,
        turnover_max=10.0,
        min_volume_ratio=1.0,
        require_hist_zt=True
    )

    print(f"📊 实时过滤漏斗: 主板={stats['total_main_board']} | 市值={stats['pass_market_cap']} | 换手={stats['pass_turnover']} | 量比={stats['pass_volume_ratio']} | 涨幅={stats['pass_pct']} | 最终命中={stats['pass_hist_zt']}")

    # 3. 入库保存
    if df_res is not None and not df_res.empty:
        save_screen_results(today_str, df_res)
        print(f"🎉 成功筛选出 {len(df_res)} 只实时标的，已持久化写入本地 stock_history.db 数据库！")
    else:
        print(f"⚠️ 今日 14:30 无符合尾盘买入形态的标的。")

    # 4. 企业微信推送
    if DEFAULT_WEBHOOK:
        notifier = WeComNotifier(DEFAULT_WEBHOOK)
        if df_res is None or df_res.empty:
            content = f"> **时间**：{today_str} {time_str}\n> **选股结果**：14:30 暂无符合尾盘形态标的，严格保持【空仓】纪律。"
        else:
            lines = [
                f"### ⚡ 14:30 尾盘战法精选标的",
                f"> **选股时间**：`{today_str} {time_str}`",
                f"> **命中数量**：`{len(df_res)}` 只",
                f"> **操作纪律**：确认分时均线上方、偏离度<=0.8%分批介入，次日早盘冲高无条件清仓！\n"
            ]
            for _, row in df_res.iterrows():
                lines.append(f"- **{row['股票名称']}** (`{row['股票代码']}`) | 现价: `¥{row['最新价']}` | 涨幅: `+{row['涨跌幅(%)']}%` | 换手: `{row['换手率(%)']}%` | 量比: `{row['量比']}` | 市值: `{row['总市值(亿元)']}亿`")
            content = "\n".join(lines)
            
        push_res = notifier.send_markdown("📈 14:30 尾盘博弈实时推荐", content)
        print(f"🔔 企业微信实时推送状态: {push_res}")

if __name__ == "__main__":
    run_tail_task()
