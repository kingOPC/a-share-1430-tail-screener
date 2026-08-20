import py_compile

app_code = '''import os
import datetime
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="A股 14:30 尾盘博弈选股工具",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("📈 A股 14:30 尾盘战法 Web 选股工具")

st.markdown("""
**核心底层逻辑：** 规避早盘拉高诱多，在 14:30-15:00 尾盘定型期选择资金活跃、日内无套牢盘的强势股，博弈次日早盘冲高溢价。  
**核心铁律：** 次日早盘无条件清仓（唯二例外：缩量涨停、一字涨停）。无标的坚决空仓！
""")

# 默认固定绑定 Token 与 Webhook，无需每次手动输入
DEFAULT_TOKEN = os.environ.get(
    "TUSHARE_TOKEN", 
    "a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4"
)

DEFAULT_WEBHOOK = os.environ.get(
    "WECOM_WEBHOOK", 
    "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641"
)

# === 侧边栏配置 ===
st.sidebar.header("⚙️ 参数与推送设置")
tushare_token = st.sidebar.text_input("1. Tushare API Token", value=DEFAULT_TOKEN, type="password", help="已默认绑定您的 2000 积分 Token")

st.sidebar.subheader("🔔 企业微信设置")
wecom_webhook = st.sidebar.text_input("企业微信 Webhook 地址", value=DEFAULT_WEBHOOK)
auto_push_wecom = st.sidebar.checkbox("选股完成后自动推送至群聊", value=True)

if st.sidebar.button("🔔 发送微信测试推送", use_container_width=True):
    from wecom_notifier import WeComNotifier
    res = WeComNotifier(wecom_webhook).send_markdown("🔔 选股工具测试推送", "> 企业微信连接测试成功！当前服务运行正常。")
    if res.get("errcode") == 0:
        st.sidebar.success("✅ 发送成功！请在企业微信群查收。")
    else:
        st.sidebar.error(f"❌ 失败: {res.get('errmsg')}")

st.sidebar.subheader("📊 策略过滤参数")
selected_date = st.sidebar.date_input("选择选股日期", datetime.date.today())
date_str = selected_date.strftime('%Y%m%d')

min_cap, max_cap = st.sidebar.slider("总市值范围 (亿元)", 10.0, 1000.0, (50.0, 500.0), 10.0)
pct_min, pct_max = st.sidebar.slider("当日涨幅区间 (%)", 0.0, 10.0, (3.0, 5.0), 0.1)
turnover_min, turnover_max = st.sidebar.slider("换手率区间 (%)", 1.0, 20.0, (5.0, 10.0), 0.5)

# === 主页面中心按钮 ===
st.write("---")
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    run_button = st.button("🚀 立即执行 14:30 尾盘选股", type="primary", use_container_width=True)
st.write("---")

if run_button:
    if not tushare_token:
        st.error("⚠️ 请输入您的 Tushare API Token！")
    else:
        try:
            from tushare_screener import TushareTailScreener
            from wecom_notifier import WeComNotifier

            with st.spinner(f"正在通过 Tushare API 获取 {date_str} 市场行情并进行 8 步策略筛选..."):
                screener = TushareTailScreener(token=tushare_token)
                df_res = screener.screen_stocks(
                    trade_date=date_str,
                    min_cap_billion=min_cap,
                    max_cap_billion=max_cap
                )

                if df_res is None or df_res.empty:
                    st.warning("⚠️ 今日无符合全部 8 个条件的标的！按照纪律，请严格保持【空仓】。")
                    if auto_push_wecom and wecom_webhook:
                        WeComNotifier(wecom_webhook).push_stock_results(date_str, pd.DataFrame())
                else:
                    st.success(f"🎉 成功筛选出 {len(df_res)} 只符合尾盘买入形态的标的！")
                    st.dataframe(df_res, use_container_width=True)

                    csv = df_res.to_csv(index=False).encode('utf-8-sig')
                    st.download_button(
                        label="📥 导出选股结果为 CSV",
                        data=csv,
                        file_name=f"tail_stocks_{date_str}.csv",
                        mime="text/csv",
                    )

                    if auto_push_wecom and wecom_webhook:
                        notifier = WeComNotifier(wecom_webhook)
                        push_res = notifier.push_stock_results(date_str, df_res)
                        if push_res.get("errcode") == 0:
                            st.success("✅ 选股结果已成功自动推送至企业微信群！")
                        else:
                            st.warning(f"企业微信推送失败: {push_res.get('errmsg')}")

                    st.info(\"\"\"
                    **尾盘下单核查指引（14:30 - 15:00）：**
                    1. 请调出上述股票的 **1分钟分时图**。
                    2. 确认价格全天大部分时间在**分时均线（黄线）上方**。
                    3. 确认盘中创出当日新高后，尾盘贴近均线（偏离度 <= 0.8%）且**未跌破黄线**时分批介入。
                    \"\"\")

        except Exception as e:
            st.error(f"运行出错，请检查 Token 或网络。错误信息: {str(e)}")
else:
    st.info("💡 提示：您的 Token 与企业微信已默认绑定，直接点击上方红色大按钮【🚀 立即执行 14:30 尾盘选股】即可开始筛选！")
'''

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(app_code)

py_compile.compile('app.py', doraise=True)
print("✅ app.py 已成功默认固定 Token！")
