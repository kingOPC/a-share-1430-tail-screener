import os, py_compile

screener_code = '''import datetime
import pandas as pd
import tushare as ts

class TushareTailScreener:
    def __init__(self, token: str):
        ts.set_token(token)
        self.pro = ts.pro_api()

    def get_latest_trade_date(self) -> str:
        today = datetime.datetime.now().strftime('%Y%m%d')
        df_cal = self.pro.trade_cal(exchange='SSE', start_date='20260101', end_date=today, is_open='1')
        if not df_cal.empty:
            return df_cal['cal_date'].tolist()[-1]
        return today

    def get_main_board_stocks(self) -> pd.DataFrame:
        df_basic = self.pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name')
        df_basic = df_basic[~df_basic['name'].str.contains('ST|\\\\*ST|退')]
        valid_prefixes = ('600', '601', '603', '605', '000', '001')
        df_basic = df_basic[df_basic['symbol'].str.startswith(valid_prefixes)]
        return df_basic

    def screen_stocks(self, trade_date: str = None, min_cap_billion=50.0, max_cap_billion=500.0,
                      pct_min=3.0, pct_max=5.0, turnover_min=5.0, turnover_max=10.0,
                      min_volume_ratio=1.0, require_hist_zt=True) -> tuple:
        if not trade_date:
            trade_date = self.get_latest_trade_date()

        stats = {
            "total_main_board": 0, "pass_market_cap": 0, "pass_pct": 0,
            "pass_turnover": 0, "pass_volume_ratio": 0, "pass_hist_zt": 0,
            "trade_date_used": trade_date
        }

        df_stocks = self.get_main_board_stocks()
        if df_stocks.empty:
            return pd.DataFrame(), stats
        stats["total_main_board"] = len(df_stocks)

        min_mv_wan = min_cap_billion * 10000
        max_mv_wan = max_cap_billion * 10000

        df_daily_basic = self.pro.daily_basic(
            trade_date=trade_date,
            fields='ts_code,close,turnover_rate,volume_ratio,total_mv'
        )
        if df_daily_basic.empty:
            return pd.DataFrame(), stats

        df_cap = df_daily_basic[
            (df_daily_basic['total_mv'] >= min_mv_wan) &
            (df_daily_basic['total_mv'] <= max_mv_wan)
        ]
        stats["pass_market_cap"] = len(df_cap)

        df_turnover = df_cap[
            (df_cap['turnover_rate'] >= turnover_min) &
            (df_cap['turnover_rate'] <= turnover_max)
        ]
        stats["pass_turnover"] = len(df_turnover)

        df_vr = df_turnover[df_turnover['volume_ratio'] >= min_volume_ratio]
        stats["pass_volume_ratio"] = len(df_vr)

        df_daily = self.pro.daily(
            trade_date=trade_date,
            fields='ts_code,close,pct_chg'
        )
        if df_daily.empty:
            return pd.DataFrame(), stats

        df_pct = df_daily[(df_daily['pct_chg'] >= pct_min) & (df_daily['pct_chg'] <= pct_max)]
        stats["pass_pct"] = len(df_pct)

        df_merged = pd.merge(df_stocks, df_vr, on='ts_code')
        df_merged = pd.merge(df_merged, df_pct, on='ts_code')

        if df_merged.empty:
            return pd.DataFrame(), stats

        if require_hist_zt:
            valid_codes = []
            end_dt = datetime.datetime.strptime(trade_date, '%Y%m%d')
            start_date_str = (end_dt - datetime.timedelta(days=45)).strftime('%Y%m%d')

            for ts_code in df_merged['ts_code']:
                df_hist = self.pro.daily(ts_code=ts_code, start_date=start_date_str, end_date=trade_date)
                if not df_hist.empty and len(df_hist) >= 1:
                    df_past_20 = df_hist.iloc[1:21] if len(df_hist) > 1 else df_hist
                    if (df_past_20['pct_chg'] >= 9.9).sum() >= 1:
                        valid_codes.append(ts_code)

            df_result = df_merged[df_merged['ts_code'].isin(valid_codes)].copy()
        else:
            df_result = df_merged.copy()

        stats["pass_hist_zt"] = len(df_result)

        df_result['total_mv_billion'] = (df_result['total_mv'] / 10000).round(2)
        df_result['pct_chg'] = df_result['pct_chg'].round(2)
        df_result['turnover_rate'] = df_result['turnover_rate'].round(2)
        df_result['volume_ratio'] = df_result['volume_ratio'].round(2)

        final_df = df_result[[
            'ts_code', 'name', 'close_x', 'pct_chg', 'turnover_rate',
            'volume_ratio', 'total_mv_billion'
        ]].rename(columns={
            'ts_code': '股票代码',
            'name': '股票名称',
            'close_x': '最新价',
            'pct_chg': '涨跌幅(%)',
            'turnover_rate': '换手率(%)',
            'volume_ratio': '量比',
            'total_mv_billion': '总市值(亿元)'
        })

        return final_df, stats
'''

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

DEFAULT_TOKEN = os.environ.get("TUSHARE_TOKEN", "a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4")
DEFAULT_WEBHOOK = os.environ.get("WECOM_WEBHOOK", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641")

st.sidebar.header("⚙️ 参数与推送设置")
tushare_token = st.sidebar.text_input("1. Tushare API Token", value=DEFAULT_TOKEN, type="password")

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

default_date = datetime.date.today()
if datetime.datetime.now().hour < 15:
    default_date = default_date - datetime.timedelta(days=1)

selected_date = st.sidebar.date_input("选择选股日期", default_date)
date_str = selected_date.strftime('%Y%m%d')

min_cap, max_cap = st.sidebar.slider("总市值范围 (亿元)", 10.0, 1000.0, (50.0, 500.0), 10.0)
pct_min, pct_max = st.sidebar.slider("当日涨幅区间 (%)", 0.0, 10.0, (3.0, 5.0), 0.1)
turnover_min, turnover_max = st.sidebar.slider("换手率区间 (%)", 1.0, 20.0, (5.0, 10.0), 0.5)
min_vr = st.sidebar.number_input("最小量比 (>=)", value=1.0, step=0.1)
require_zt = st.sidebar.checkbox("近 20 个交易日必须有涨停", value=True)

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

            with st.spinner(f"正在通过 Tushare API 获取 {date_str} 市场行情并进行筛选..."):
                screener = TushareTailScreener(token=tushare_token)
                df_res, stats = screener.screen_stocks(
                    trade_date=date_str,
                    min_cap_billion=min_cap,
                    max_cap_billion=max_cap,
                    pct_min=pct_min,
                    pct_max=pct_max,
                    turnover_min=turnover_min,
                    turnover_max=turnover_max,
                    min_volume_ratio=min_vr,
                    require_hist_zt=require_zt
                )

                st.subheader(f"📊 选股漏斗过滤诊断 ({date_str})")
                m1, m2, m3, m4, m5, m6 = st.columns(6)
                m1.metric("主板总数", f"{stats['total_main_board']} 只")
                m2.metric("符合市值", f"{stats['pass_market_cap']} 只")
                m3.metric("符合换手率", f"{stats['pass_turnover']} 只")
                m4.metric("符合量比", f"{stats['pass_volume_ratio']} 只")
                m5.metric("符合涨幅(3-5%)", f"{stats['pass_pct']} 只")
                m6.metric("最终命中", f"{stats['pass_hist_zt']} 只")

                if df_res is None or df_res.empty:
                    st.warning(f"⚠️ {date_str} 无符合全部条件的标的！按照纪律，请严格保持【空仓】。")
                    if stats['total_main_board'] > 0 and stats['pass_market_cap'] == 0:
                        st.info("💡 提示：所选日期若为休市日，无行情数据。请切换至已收盘的历史交易日测试。")
                    if auto_push_wecom and wecom_webhook:
                        WeComNotifier(wecom_webhook).push_stock_results(date_str, pd.DataFrame())
                else:
                    st.success(f"🎉 成功筛选出 {len(df_res)} 只标的！")
                    st.dataframe(df_res, use_container_width=True)

                    csv = df_res.to_csv(index=False).encode('utf-8-sig')
                    st.download_button(
                        label="📥 导出选股结果为 CSV",
                        data=csv,
                        file_name=f"tail_stocks_{date_str}.csv",
                        mime="text/csv",
                    )

                    if auto_push_wecom and wecom_webhook:
                        push_res = WeComNotifier(wecom_webhook).push_stock_results(date_str, df_res)
                        if push_res.get("errcode") == 0:
                            st.success("✅ 选股结果已自动推送至企业微信群！")
                        else:
                            st.warning(f"推送失败: {push_res.get('errmsg')}")

        except Exception as e:
            st.error(f"运行出错: {str(e)}")
'''

with open('tushare_screener.py', 'w', encoding='utf-8') as f:
    f.write(screener_code)

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(app_code)

py_compile.compile('tushare_screener.py', doraise=True)
py_compile.compile('app.py', doraise=True)
py_compile.compile('wecom_notifier.py', doraise=True)
print("✅ 全部 3 个模块均已就绪并完成编译校验！")
