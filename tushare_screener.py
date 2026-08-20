import datetime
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
        df_basic = df_basic[~df_basic['name'].str.contains('ST|\\*ST|退')]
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
