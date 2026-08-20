import os
import time
import datetime
import pandas as pd
from tushare_screener import TushareTailScreener
from wecom_notifier import WeComNotifier
from db_manager import save_screen_results

DEFAULT_TOKEN = os.environ.get("TUSHARE_TOKEN", "a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4")
DEFAULT_WEBHOOK = os.environ.get("WECOM_WEBHOOK", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641")

def wait_for_data_ready(screener: TushareTailScreener, trade_date: str, max_retries: int = 6, delay_sec: int = 300) -> bool:
    """检查 Tushare 当日 daily_basic 数据是否已完整入库"""
    for i in range(max_retries):
        try:
            df_check = screener.pro.daily_basic(trade_date=trade_date, fields='ts_code,close,turnover_rate', limit=10)
            if not df_check.empty and len(df_check) >= 5:
                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] ✅ Tushare {trade_date} 行情数据已准备就绪！")
                return True
        except Exception as e:
            print(f"检查数据异常: {e}")
        
        if i < max_retries - 1:
            print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] ⏳ {trade_date} 数据尚未完全入库，等待 {delay_sec // 60} 分钟后进行第 {i+1}/{max_retries} 次重试...")
            time.sleep(delay_sec)
    
    return False

def run_daily_update():
    now = datetime.datetime.now()
    today_str = now.strftime('%Y%m%d')
    print(f"\n================ [{now.strftime('%Y-%m-%d %H:%M:%S')}] 开始自动更新任务 ================")
    
    screener = TushareTailScreener(token=DEFAULT_TOKEN)
    
    # 智能判断目标日期：如果当前时间在 15:00 之前（未收盘），自动取上一个已收盘交易日进行测试
    if now.hour < 15:
        target_date = screener.get_latest_trade_date()
        print(f"💡 当前处于盘前/盘中时段（未收盘），自动切换至最近已收盘交易日: {target_date}")
    else:
        target_date = today_str
        # 盘后需先确认是否为开市日
        try:
            cal_df = screener.pro.trade_cal(exchange='SSE', start_date=today_str, end_date=today_str)
            if cal_df.empty or cal_df.iloc[0]['is_open'] == 0:
                print(f"⏩ 今天 ({today_str}) 为休市日/周末，跳过执行。")
                return
        except Exception as e:
            print(f"获取交易日历失败: {e}")
            return

    # 等待/确认数据是否就绪
    if not wait_for_data_ready(screener, target_date, max_retries=6, delay_sec=300):
        print(f"❌ 超过最大重试次数，Tushare {target_date} 数据尚未更新完毕，终止本次任务。")
        return

    # 执行选股
    print(f"🔍 正在对 {target_date} 市场数据进行尾盘战法策略筛选...")
    df_res, stats = screener.screen_stocks(
        trade_date=target_date,
        min_cap_billion=50.0,
        max_cap_billion=500.0,
        pct_min=3.0,
        pct_max=5.0,
        turnover_min=5.0,
        turnover_max=10.0,
        min_volume_ratio=1.0,
        require_hist_zt=True
    )
    
    print(f"📊 选股漏斗统计: 主板={stats['total_main_board']} | 市值={stats['pass_market_cap']} | 换手={stats['pass_turnover']} | 涨幅={stats['pass_pct']} | 最终命中={stats['pass_hist_zt']}")

    # 入库持久化
    if df_res is not None and not df_res.empty:
        save_screen_results(target_date, df_res)
        print(f"🎉 成功筛选出 {len(df_res)} 只标的，已持久化写入本地 stock_history.db 数据库！")
    else:
        print(f"⚠️ {target_date} 无符合条件标的，按纪律保持空仓。")

    # 企业微信推送
    if DEFAULT_WEBHOOK:
        notifier = WeComNotifier(DEFAULT_WEBHOOK)
        push_res = notifier.push_stock_results(target_date, df_res if df_res is not None else pd.DataFrame())
        print(f"🔔 企业微信推送状态: {push_res}")

if __name__ == "__main__":
    run_daily_update()
