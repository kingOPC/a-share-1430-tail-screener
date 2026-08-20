import datetime
import requests
import pandas as pd
import tushare as ts

class RealtimeTailScreener:
    def __init__(self, tushare_token: str):
        ts.set_token(tushare_token)
        self.pro = ts.pro_api()

    def get_main_board_stock_list(self) -> list:
        """获取主板非ST股票列表"""
        df_basic = self.pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name')
        df_basic = df_basic[~df_basic['name'].str.contains('ST|\\*ST|退')]
        valid_prefixes = ('600', '601', '603', '605', '000', '001')
        df_basic = df_basic[df_basic['symbol'].str.startswith(valid_prefixes)]
        
        # 转换为腾讯接口格式: sh600000, sz000001
        stocks = []
        for _, row in df_basic.iterrows():
            ts_code = row['ts_code']
            symbol = row['symbol']
            name = row['name']
            prefix = "sh" if ts_code.endswith(".SH") else "sz"
            stocks.append({
                "ts_code": ts_code,
                "symbol": symbol,
                "name": name,
                "tx_code": f"{prefix}{symbol}"
            })
        return stocks

    def fetch_realtime_quotes(self, stock_list: list) -> pd.DataFrame:
        """批量从腾讯行情源并发拉取实时快照 (每批 300 只)"""
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Referer": "https://finance.qq.com"
        }
        all_rows = []
        batch_size = 300
        tx_codes = [s["tx_code"] for s in stock_list]

        for i in range(0, len(tx_codes), batch_size):
            batch = tx_codes[i:i + batch_size]
            url = f"https://qt.gtimg.cn/q={','.join(batch)}"
            try:
                resp = requests.get(url, headers=headers, timeout=8)
                resp.encoding = 'gbk'
                lines = resp.text.strip().split(';')
                for line in lines:
                    line = line.strip()
                    if not line or '=' not in line:
                        continue
                    parts = line.split('=')
                    raw_data = parts[1].replace('"', '').split('~')
                    if len(raw_data) > 49:
                        name = raw_data[1]
                        symbol = raw_data[2]
                        latest_price = float(raw_data[3]) if raw_data[3] else 0.0
                        pct_chg = float(raw_data[32]) if raw_data[32] else 0.0
                        turnover_rate = float(raw_data[38]) if raw_data[38] else 0.0
                        total_mv = float(raw_data[45]) if raw_data[45] else 0.0
                        volume_ratio = float(raw_data[49]) if raw_data[49] else 0.0
                        
                        all_rows.append({
                            "symbol": symbol,
                            "name": name,
                            "latest_price": latest_price,
                            "pct_chg": pct_chg,
                            "turnover_rate": turnover_rate,
                            "total_mv_billion": total_mv,
                            "volume_ratio": volume_ratio
                        })
            except Exception as e:
                print(f"获取实时快照批次异常: {e}")
        return pd.DataFrame(all_rows)

    def screen_realtime_stocks(self, min_cap_billion=50.0, max_cap_billion=500.0,
                               pct_min=3.0, pct_max=5.0, turnover_min=5.0, turnover_max=10.0,
                               min_volume_ratio=1.0, require_hist_zt=True) -> tuple:
        """14:30 实时过滤与历史涨停双重交叉验证"""
        stats = {
            "total_main_board": 0, "pass_market_cap": 0, "pass_turnover": 0,
            "pass_volume_ratio": 0, "pass_pct": 0, "pass_hist_zt": 0,
            "timestamp": datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

        stock_list = self.get_main_board_stock_list()
        stats["total_main_board"] = len(stock_list)
        if not stock_list:
            return pd.DataFrame(), stats

        # 1. 批量抓取盘中实时快照
        df_realtime = self.fetch_realtime_quotes(stock_list)
        if df_realtime.empty:
            return pd.DataFrame(), stats

        # 2. 市值过滤 (50-500 亿)
        df_cap = df_realtime[
            (df_realtime['total_mv_billion'] >= min_cap_billion) & 
            (df_realtime['total_mv_billion'] <= max_cap_billion)
        ]
        stats["pass_market_cap"] = len(df_cap)

        # 3. 换手率过滤 (5%-10%)
        df_turnover = df_cap[
            (df_cap['turnover_rate'] >= turnover_min) & 
            (df_cap['turnover_rate'] <= turnover_max)
        ]
        stats["pass_turnover"] = len(df_turnover)

        # 4. 量比过滤 (>=1.0)
        df_vr = df_turnover[df_turnover['volume_ratio'] >= min_volume_ratio]
        stats["pass_volume_ratio"] = len(df_vr)

        # 5. 当日实时涨幅过滤 (3%-5%)
        df_pct = df_vr[
            (df_vr['pct_chg'] >= pct_min) & 
            (df_vr['pct_chg'] <= pct_max)
        ]
        stats["pass_pct"] = len(df_pct)

        if df_pct.empty:
            return pd.DataFrame(), stats

        # 6. Tushare 历史 20 日涨停核验
        if require_hist_zt:
            valid_symbols = []
            today_str = datetime.datetime.now().strftime('%Y%m%d')
            start_date_str = (datetime.datetime.now() - datetime.timedelta(days=45)).strftime('%Y%m%d')

            for symbol in df_pct['symbol']:
                ts_code = f"{symbol}.SH" if symbol.startswith('6') else f"{symbol}.SZ"
                try:
                    df_hist = self.pro.daily(ts_code=ts_code, start_date=start_date_str, end_date=today_str)
                    if not df_hist.empty and len(df_hist) >= 1:
                        # 过去 20 个交易日（不含今天）是否出现过涨停
                        df_past_20 = df_hist.iloc[1:21] if len(df_hist) > 1 else df_hist
                        if (df_past_20['pct_chg'] >= 9.9).sum() >= 1:
                            valid_symbols.append(symbol)
                except Exception:
                    continue

            df_result = df_pct[df_pct['symbol'].isin(valid_symbols)].copy()
        else:
            df_result = df_pct.copy()

        stats["pass_hist_zt"] = len(df_result)

        df_result['股票代码'] = df_result['symbol'].apply(lambda s: f"{s}.SH" if s.startswith('6') else f"{s}.SZ")
        df_result = df_result.rename(columns={
            'name': '股票名称',
            'latest_price': '最新价',
            'pct_chg': '涨跌幅(%)',
            'turnover_rate': '换手率(%)',
            'volume_ratio': '量比',
            'total_mv_billion': '总市值(亿元)'
        })

        final_df = df_result[[
            '股票代码', '股票名称', '最新价', '涨跌幅(%)', 
            '换手率(%)', '量比', '总市值(亿元)'
        ]]

        return final_df, stats
