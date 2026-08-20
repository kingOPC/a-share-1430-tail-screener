import sqlite3
import datetime
import pandas as pd

DB_PATH = "stock_history.db"

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute('''
        CREATE TABLE IF NOT EXISTS screen_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_date TEXT,
            screen_time TEXT,
            ts_code TEXT,
            stock_name TEXT,
            close_price REAL,
            pct_chg REAL,
            turnover_rate REAL,
            volume_ratio REAL,
            total_mv_billion REAL
        )
        ''')
        conn.commit()

def save_screen_results(trade_date: str, df: pd.DataFrame):
    if df is None or df.empty:
        return
    init_db()
    now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        # 清除同日期已有的旧记录（避免同日多次筛选重复堆叠），保留最新执行
        c.execute("DELETE FROM screen_records WHERE trade_date = ?", (trade_date,))
        for _, row in df.iterrows():
            c.execute('''
            INSERT INTO screen_records 
            (trade_date, screen_time, ts_code, stock_name, close_price, pct_chg, turnover_rate, volume_ratio, total_mv_billion)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                trade_date,
                now_str,
                row.get('股票代码', ''),
                row.get('股票名称', ''),
                float(row.get('最新价', 0)),
                float(row.get('涨跌幅(%)', 0)),
                float(row.get('换手率(%)', 0)),
                float(row.get('量比', 0)),
                float(row.get('总市值(亿元)', 0))
            ))
        conn.commit()

def get_history_trade_dates() -> list:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql("SELECT DISTINCT trade_date FROM screen_records ORDER BY trade_date DESC", conn)
        if not df.empty:
            return df['trade_date'].tolist()
    return []

def load_history_records(trade_date: str = None) -> pd.DataFrame:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        if trade_date and trade_date != "全部日期":
            query = "SELECT trade_date, screen_time, ts_code, stock_name, close_price, pct_chg, turnover_rate, volume_ratio, total_mv_billion FROM screen_records WHERE trade_date = ? ORDER BY id DESC"
            df = pd.read_sql(query, conn, params=(trade_date,))
        else:
            query = "SELECT trade_date, screen_time, ts_code, stock_name, close_price, pct_chg, turnover_rate, volume_ratio, total_mv_billion FROM screen_records ORDER BY trade_date DESC, id DESC"
            df = pd.read_sql(query, conn)

    if not df.empty:
        df = df.rename(columns={
            'trade_date': '交易日期',
            'screen_time': '选股时间',
            'ts_code': '股票代码',
            'stock_name': '股票名称',
            'close_price': '最新价',
            'pct_chg': '涨跌幅(%)',
            'turnover_rate': '换手率(%)',
            'volume_ratio': '量比',
            'total_mv_billion': '总市值(亿元)'
        })
    return df

def clear_all_history():
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute("DELETE FROM screen_records")
        conn.commit()
