import datetime
import requests
import pandas as pd
import tushare as ts

class RealtimeTailScreener:
    def __init__(self, tushare_token: str):
        ts.set_token(tushare_token)
        self.pro = ts.pro_api()

    def check_market_sentiment(self) -> tuple:
        """【反制规则1】大盘情绪熔断：上证指数走势校验"""
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.qq.com"}
        try:
            resp = requests.get("https://qt.gtimg.cn/q=sh000001", headers=headers, timeout=5)
            parts = resp.text.split('~')
            if len(parts) > 32:
                sh_pct = float(parts[32])
                sh_price = float(parts[3])
                # 若大盘单日大跌超过 -0.8%，触发全市场防御熔断
                if sh_pct <= -0.8:
                    return False, f"⚠️ 大盘情绪熔断：上证指数跌幅已达 {sh_pct}%，系统强制执行空仓纪律！"
                return True, f"✅ 大盘环境正常（上证指数: {sh_pct:+0.2f}%）"
        except Exception as e:
            return True, f"大盘检查跳过: {e}"
        return True, "大盘正常"

    def get_main_board_stock_list(self) -> list:
        df_basic = self.pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name')
        df_basic = df_basic[~df_basic['name'].str.contains('ST|\\*ST|退')]
        valid_prefixes = ('600', '601', '603', '605', '000', '001')
        df_basic = df_basic[df_basic['symbol'].str.startswith(valid_prefixes)]
        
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

    def verify_intraday_structure(self, tx_code: str) -> tuple:
        """【反制规则2】分时真实均线（VWAP）核验：剔除尾盘突击拉升"""
        url = f"https://data.gtimg.cn/flashdata/hushen/minute/{tx_code}.js"
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.qq.com"}
        try:
            resp = requests.get(url, headers=headers, timeout=5)
            text = resp.text.strip()
            if not text or '\\n' not in text:
                return True, 0.0  # 无法获取时降级通过
            
            lines = [l.strip() for l in text.split('\\n') if l.strip() and not l.startswith('min_data=')]
            if len(lines) < 30:
                return True, 0.0

            total_amount = 0.0
            total_volume = 0
            latest_price = 0.0
            above_vwap_count = 0
            valid_bars = 0

            for line in lines:
                parts = line.split()
                if len(parts) >= 3:
                    price = float(parts[1])
                    vol = int(parts[2])  # 累计量
                    latest_price = price
                    valid_bars += 1

            # 获取当前腾讯快照精确分时均价
            q_resp = requests.get(f"https://qt.gtimg.cn/q={tx_code}", headers=headers, timeout=5)
            q_parts = q_resp.text.split('~')
            if len(q_parts) > 37:
                # 成交额(万元) / 成交量(手) / 100 得到分时均价
                amount = float(q_parts[37]) if q_parts[37] else 0.0
                vol_hands = float(q_parts[36]) if q_parts[36] else 0.0
                current_p = float(q_parts[3])
                if vol_hands > 0:
                    vwap = (amount * 10000) / (vol_hands * 100)
                    bias = (current_p - vwap) / vwap * 100
                    # 规则：价格必须在分时黄线上方，且贴近黄线 (偏离度 0% ~ 1.5%)
                    if current_p >= vwap and bias <= 1.5:
                        return True, bias
                    else:
                        return False, bias
        except Exception:
            return True, 0.0
        return True, 0.0

    def screen_realtime_stocks(self, min_cap_billion=50.0, max_cap_billion=500.0,
                               pct_min=3.0, pct_max=5.0, turnover_min=5.0, turnover_max=10.0,
                               min_volume_ratio=1.0, require_hist_zt=True) -> tuple:
        stats = {
            "total_main_board": 0, "pass_market_cap": 0, "pass_turnover": 0,
            "pass_volume_ratio": 0, "pass_pct": 0, "pass_hist_zt": 0,
            "pass_vwap_anti_fake": 0, "market_status": "",
            "timestamp": datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

        # 1. 检查大盘熔断状态
        market_ok, market_msg = self.check_market_sentiment()
        stats["market_status"] = market_msg
        if not market_ok:
            return pd.DataFrame(), stats

        stock_list = self.get_main_board_stock_list()
        stats["total_main_board"] = len(stock_list)
        if not stock_list:
            return pd.DataFrame(), stats

        # 2. 批量拉取实时快照
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.qq.com"}
        all_rows = []
        batch_size = 300
        tx_codes = [s["tx_code"] for s in stock_list]

        for i in range(0, len(tx_codes), batch_size):
            batch = tx_codes[i:i + batch_size]
            url = f"https://qt.gtimg.cn/q={','.join(batch)}"
            try:
                resp = requests.get(url, headers=headers, timeout=8)
                resp.encoding = 'gbk'
                for line in resp.text.strip().split(';'):
                    if not line or '=' not in line:
                        continue
                    raw_data = line.split('=')[1].replace('"', '').split('~')
                    if len(raw_data) > 49:
                        all_rows.append({
                            "tx_code": line.split('=')[0].replace('v_', '').strip(),
                            "symbol": raw_data[2],
                            "name": raw_data[1],
                            "latest_price": float(raw_data[3]) if raw_data[3] else 0.0,
                            "pct_chg": float(raw_data[32]) if raw_data[32] else 0.0,
                            "turnover_rate": float(raw_data[38]) if raw_data[38] else 0.0,
                            "total_mv_billion": float(raw_data[45]) if raw_data[45] else 0.0,
                            "volume_ratio": float(raw_data[49]) if raw_data[49] else 0.0
                        })
            except Exception:
                pass

        df_realtime = pd.DataFrame(all_rows)
        if df_realtime.empty:
            return pd.DataFrame(), stats

        # 3. 市值/换手/量比/涨幅初筛
        df_cap = df_realtime[(df_realtime['total_mv_billion'] >= min_cap_billion) & (df_realtime['total_mv_billion'] <= max_cap_billion)]
        stats["pass_market_cap"] = len(df_cap)

        df_turnover = df_cap[(df_cap['turnover_rate'] >= turnover_min) & (df_cap['turnover_rate'] <= turnover_max)]
        stats["pass_turnover"] = len(df_turnover)

        df_vr = df_turnover[df_turnover['volume_ratio'] >= min_volume_ratio]
        stats["pass_volume_ratio"] = len(df_vr)

        df_pct = df_vr[(df_vr['pct_chg'] >= pct_min) & (df_vr['pct_chg'] <= pct_max)]
        stats["pass_pct"] = len(df_pct)

        if df_pct.empty:
            return pd.DataFrame(), stats

        # 4. Tushare 历史涨停基因验证
        if require_hist_zt:
            valid_symbols = []
            today_str = datetime.datetime.now().strftime('%Y%m%d')
            start_date_str = (datetime.datetime.now() - datetime.timedelta(days=45)).strftime('%Y%m%d')
            for symbol in df_pct['symbol']:
                ts_code = f"{symbol}.SH" if symbol.startswith('6') else f"{symbol}.SZ"
                try:
                    df_hist = self.pro.daily(ts_code=ts_code, start_date=start_date_str, end_date=today_str)
                    if not df_hist.empty and len(df_hist) > 1:
                        df_past_20 = df_hist.iloc[1:21]
                        if (df_past_20['pct_chg'] >= 9.9).sum() >= 1:
                            valid_symbols.append(symbol)
                except Exception:
                    continue
            df_hist_passed = df_pct[df_pct['symbol'].isin(valid_symbols)].copy()
        else:
            df_hist_passed = df_pct.copy()

        stats["pass_hist_zt"] = len(df_hist_passed)

        if df_hist_passed.empty:
            return pd.DataFrame(), stats

        # 5. 【核心反制】分时均线真实度与偏离度校验
        final_list = []
        for _, row in df_hist_passed.iterrows():
            passed, bias = self.verify_intraday_structure(row['tx_code'])
            if passed:
                row_dict = row.to_dict()
                row_dict['均线偏离(%)'] = round(bias, 2)
                final_list.append(row_dict)

        df_final = pd.DataFrame(final_list)
        stats["pass_vwap_anti_fake"] = len(df_final)

        if df_final.empty:
            return pd.DataFrame(), stats

        df_final['股票代码'] = df_final['symbol'].apply(lambda s: f"{s}.SH" if s.startswith('6') else f"{s}.SZ")
        df_final = df_final.rename(columns={
            'name': '股票名称',
            'latest_price': '最新价',
            'pct_chg': '涨跌幅(%)',
            'turnover_rate': '换手率(%)',
            'volume_ratio': '量比',
            'total_mv_billion': '总市值(亿元)'
        })

        return df_final[[
            '股票代码', '股票名称', '最新价', '涨跌幅(%)', 
            '换手率(%)', '量比', '均线偏离(%)', '总市值(亿元)'
        ]], stats
