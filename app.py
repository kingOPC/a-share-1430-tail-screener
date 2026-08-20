import os
import datetime
import pandas as pd
import streamlit as st
from db_manager import save_screen_results, get_history_trade_dates, load_history_records, clear_all_history
from realtime_screener import RealtimeTailScreener
from tushare_screener import TushareTailScreener
from wecom_notifier import WeComNotifier

st.set_page_config(
    page_title="A股 14:30 尾盘博弈选股系统",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("📈 A股 14:30 尾盘战法（实时+历史回测）")

st.markdown("""
**核心底层逻辑：** 规避早盘拉高诱多，在 14:30-15:00 尾盘定型期选择资金活跃、日内无套牢盘的强势股，博弈次日早盘冲高溢价。  
**核心铁律：** 次日早盘无条件清仓（唯二例外：缩量涨停、一字涨停）。无标的坚决空仓！
""")

DEFAULT_TOKEN = os.environ.get("TUSHARE_TOKEN", "a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4")
DEFAULT_WEBHOOK = os.environ.get("WECOM_WEBHOOK", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641")

st.sidebar.header("⚙️ 参数与推送设置")
tushare_token = st.sidebar.text_input("1. Tushare API Token", value=DEFAULT_TOKEN, type="password")

st.sidebar.subheader("🔔 企业微信设置")
wecom_webhook = st.sidebar.text_input("企业微信 Webhook 地址", value=DEFAULT_WEBHOOK)
auto_push_wecom = st.sidebar.checkbox("选股完成后自动推送至群聊", value=True)

if st.sidebar.button("🔔 发送微信测试推送", use_container_width=True):
    res = WeComNotifier(wecom_webhook).send_markdown("🔔 选股工具测试推送", "> 企业微信连接测试成功！当前服务运行正常。")
    if res.get("errcode") == 0:
        st.sidebar.success("✅ 发送成功！请在企业微信群查收。")
    else:
        st.sidebar.error(f"❌ 失败: {res.get('errmsg')}")

st.sidebar.subheader("📊 策略过滤参数")
min_cap, max_cap = st.sidebar.slider("总市值范围 (亿元)", 10.0, 1000.0, (50.0, 500.0), 10.0)
pct_min, pct_max = st.sidebar.slider("当日涨幅区间 (%)", 0.0, 10.0, (3.0, 5.0), 0.1)
turnover_min, turnover_max = st.sidebar.slider("换手率区间 (%)", 1.0, 20.0, (5.0, 10.0), 0.5)
min_vr = st.sidebar.number_input("最小量比 (>=)", value=1.0, step=0.1)
require_zt = st.sidebar.checkbox("近 20 个交易日必须有涨停", value=True)

tab1, tab2, tab3 = st.tabs(["⚡ 盘中实时选股 (14:30模式)", "🔍 历史收盘回测", "📜 历史选股记录库"])

# --- Tab 1: 盘中实时选股 ---
with tab1:
    st.info("💡 **腾讯实时行情源**：在盘中交易时间（推荐 14:30~14:55）点击，实时抓取盘中最新分时量比与涨跌幅。")
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        btn_realtime = st.button("⚡ 立即抓取 14:30 盘中实时股票", type="primary", use_container_width=True)

    if btn_realtime:
        try:
            with st.spinner("正在通过腾讯毫秒级行情源与 Tushare 历史数据进行双重过滤..."):
                r_screener = RealtimeTailScreener(tushare_token=tushare_token)
                df_res, stats = r_screener.screen_realtime_stocks(
                    min_cap_billion=min_cap,
                    max_cap_billion=max_cap,
                    pct_min=pct_min,
                    pct_max=pct_max,
                    turnover_min=turnover_min,
                    turnover_max=turnover_max,
                    min_volume_ratio=min_vr,
                    require_hist_zt=require_zt
                )

                st.subheader(f"📊 实时漏斗诊断 ({stats['timestamp']})")
                m1, m2, m3, m4, m5, m6 = st.columns(6)
                m1.metric("主板总数", f"{stats['total_main_board']} 只")
                m2.metric("符合市值", f"{stats['pass_market_cap']} 只")
                m3.metric("符合换手率", f"{stats['pass_turnover']} 只")
                m4.metric("符合量比", f"{stats['pass_volume_ratio']} 只")
                m5.metric("符合涨幅", f"{stats['pass_pct']} 只")
                m6.metric("最终命中", f"{stats['pass_hist_zt']} 只")

                if df_res.empty:
                    st.warning("⚠️ 当前无符合条件的实时标的，请保持空仓。")
                else:
                    today_str = datetime.datetime.now().strftime('%Y%m%d')
                    save_screen_results(today_str, df_res)
                    st.success(f"🎉 实时命中 {len(df_res)} 只标的！")
                    st.dataframe(df_res, use_container_width=True)

                    if auto_push_wecom and wecom_webhook:
                        WeComNotifier(wecom_webhook).push_stock_results(today_str, df_res)
                        st.success("✅ 结果已同步推送至企业微信！")
        except Exception as e:
            st.error(f"实时选股异常: {e}")

# --- Tab 2: 历史回测 ---
with tab2:
    hist_date = st.date_input("选择历史回测日期", datetime.date.today() - datetime.timedelta(days=1))
    hist_date_str = hist_date.strftime('%Y%m%d')
    if st.button("🔍 执行历史复盘回测", use_container_width=True):
        try:
            with st.spinner(f"正在调取 {hist_date_str} 历史结算数据..."):
                t_screener = TushareTailScreener(token=tushare_token)
                df_res, stats = t_screener.screen_stocks(
                    trade_date=hist_date_str,
                    min_cap_billion=min_cap,
                    max_cap_billion=max_cap,
                    pct_min=pct_min,
                    pct_max=pct_max,
                    turnover_min=turnover_min,
                    turnover_max=turnover_max,
                    min_volume_ratio=min_vr,
                    require_hist_zt=require_zt
                )
                st.dataframe(df_res, use_container_width=True)
        except Exception as e:
            st.error(f"回测失败: {e}")

# --- Tab 3: 历史记录库 ---
with tab3:
    history_dates = get_history_trade_dates()
    if not history_dates:
        st.info("📭 暂无历史选股记录。")
    else:
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            selected_hist_date = st.selectbox("📅 筛选日期", ["全部日期"] + history_dates)
        with c3:
            st.write("")
            st.write("")
            if st.button("🗑️ 清空历史记录"):
                clear_all_history()
                st.rerun()

        df_history = load_history_records(selected_hist_date)
        st.dataframe(df_history, use_container_width=True)
