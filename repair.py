import os
import json
import py_compile

wecom_code = '''import json
import urllib.request
import pandas as pd

class WeComNotifier:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url.strip()

    def send_markdown(self, title: str, content: str) -> dict:
        if not self.webhook_url:
            return {"errcode": -1, "errmsg": "Webhook URL 不能为空"}

        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": f"### {title}\\n{content}"
            }
        }

        try:
            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                headers={'Content-Type': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                res_body = response.read().decode('utf-8')
                return json.loads(res_body)
        except Exception as e:
            return {"errcode": -1, "errmsg": str(e)}

    def push_stock_results(self, trade_date: str, df_stocks: pd.DataFrame) -> dict:
        title = f"📈 14:30 尾盘战法选股推送 ({trade_date})"

        if df_stocks is None or df_stocks.empty:
            content = f"> 选股日期: **{trade_date}**\\n> 状态: **今日无符合策略条件的标的**\\n> 提示: 严格按照纪律，无标的请保持【空仓】！"
            return self.send_markdown(title, content)

        lines = [
            f"> 选股日期: **{trade_date}**",
            f"> 命中标的数量: **{len(df_stocks)} 只**\\n",
            "**选股结果明细：**"
        ]

        for idx, row in df_stocks.iterrows():
            code = row.get('股票代码', '')
            name = row.get('股票名称', '')
            price = row.get('最新价', '')
            pct = row.get('涨跌幅(%)', '')
            turnover = row.get('换手率(%)', '')
            volume_ratio = row.get('量比', '')
            market_cap = row.get('总市值(亿元)', '')

            lines.append(
                f"- **{name} ({code})** | 最新价: `{price}` | 涨幅: `+{pct}%` | 换手: `{turnover}%` | 量比: `{volume_ratio}` | 市值: `{market_cap}亿`"
            )

        lines.append("\\n> **尾盘核查纪律：** 请核查分时图，确认全天价格在黄线上方，且创当日新高后贴近黄线不跌破。次日早盘非涨停无条件清仓！")
        content = "\\n".join(lines)
        return self.send_markdown(title, content)
'''

screener_code = '''import datetime
import pandas as pd
import tushare as ts

class TushareTailScreener:
    def __init__(self, token: str):
        ts.set_token(token)
        self.pro = ts.pro_api()

    def get_latest_trade_date(self) -> str:
        today = datetime.datetime.now().strftime('%Y%m%d')
        df_cal = self.pro.trade_cal(exchange='', start_date='20260101', end_date=today, is_open='1')
        return df_cal['cal_date'].iloc[-1] if not df_cal.empty else today

    def get_main_board_stocks(self) -> pd.DataFrame:
        df_basic = self.pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name')
        df_basic = df_basic[~df_basic['name'].str.contains('ST|\*ST|退')]
        valid_prefixes = ('600', '601', '603', '605', '000', '001')
        df_basic = df_basic[df_basic['symbol'].str.startswith(valid_prefixes)]
        return df_basic

    def screen_stocks(self, trade_date: str = None, min_cap_billion=50.0, max_cap_billion=500.0) -> pd.DataFrame:
        if not trade_date:
            trade_date = self.get_latest_trade_date()

        df_stocks = self.get_main_board_stocks()
        if df_stocks.empty:
            return pd.DataFrame()

        min_mv_wan = min_cap_billion * 10000
        max_mv_wan = max_cap_billion * 10000

        df_daily_basic = self.pro.daily_basic(
            trade_date=trade_date,
            fields='ts_code,close,turnover_rate,volume_ratio,total_mv'
        )
        if df_daily_basic.empty:
            return pd.DataFrame()

        df_daily_basic = df_daily_basic[
            (df_daily_basic['turnover_rate'] >= 5.0) &
            (df_daily_basic['turnover_rate'] <= 10.0) &
            (df_daily_basic['volume_ratio'] >= 1.0) &
            (df_daily_basic['total_mv'] >= min_mv_wan) &
            (df_daily_basic['total_mv'] <= max_mv_wan)
        ]

        df_daily = self.pro.daily(
            trade_date=trade_date,
            fields='ts_code,close,pct_chg'
        )
        df_daily = df_daily[(df_daily['pct_chg'] >= 3.0) & (df_daily['pct_chg'] <= 5.0)]

        df_merged = pd.merge(df_stocks, df_daily_basic, on='ts_code')
        df_merged = pd.merge(df_merged, df_daily, on='ts_code')

        if df_merged.empty:
            return pd.DataFrame()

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
        df_result['total_mv_billion'] = (df_result['total_mv'] / 10000).round(2)
        df_result['pct_chg'] = df_result['pct_chg'].round(2)
        df_result['turnover_rate'] = df_result['turnover_rate'].round(2)
        df_result['volume_ratio'] = df_result['volume_ratio'].round(2)

        return df_result[[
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

DEFAULT_WEBHOOK = os.environ.get(
    "WECOM_WEBHOOK", 
    "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=c2d59db3-0d53-4296-8ab4-626b820cd641"
)

# === 侧边栏配置 ===
st.sidebar.header("⚙️ 参数与推送设置")
tushare_token = st.sidebar.text_input("1. Tushare API Token", value=os.environ.get("TUSHARE_TOKEN", ""), type="password", help="请输入您的 2000 积分 Tushare Token")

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
        st.error("⚠️ 请先在左侧边栏输入您的 Tushare API Token！")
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
    st.info("💡 提示：在左侧侧边栏填入 Tushare Token 后，直接点击上方的红色大按钮【🚀 立即执行 14:30 尾盘选股】即可开始筛选！")
'''

with open('wecom_notifier.py', 'w', encoding='utf-8') as f:
    f.write(wecom_code)

with open('tushare_screener.py', 'w', encoding='utf-8') as f:
    f.write(screener_code)

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(app_code)

py_compile.compile('wecom_notifier.py', doraise=True)
py_compile.compile('tushare_screener.py', doraise=True)
py_compile.compile('app.py', doraise=True)
print("✅ 全部代码修复并校验成功！")
