import requests
import json
import pandas as pd

class WeComNotifier:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send_markdown(self, title: str, content: str) -> dict:
        if not self.webhook_url:
            return {"errcode": -1, "errmsg": "Webhook URL 为空"}
        data = {
            "msgtype": "markdown",
            "markdown": {
                "content": f"### {title}\n{content}"
            }
        }
        try:
            res = requests.post(self.webhook_url, json=data, timeout=10)
            return res.json()
        except Exception as e:
            return {"errcode": -1, "errmsg": str(e)}

    def push_stock_results(self, trade_date: str, df_stocks: pd.DataFrame) -> dict:
        if df_stocks is None or df_stocks.empty:
            content = f"> **日期**：{trade_date}\n> **选股结果**：当日无符合条件标的，按纪律保持【空仓】。"
        else:
            lines = [f"> **日期**：{trade_date}", f"> **命中数量**：{len(df_stocks)} 只\n"]
            for _, row in df_stocks.iterrows():
                lines.append(f"- **{row['股票名称']}** (`{row['股票代码']}`) | 涨幅: `{row['涨跌幅(%)']}%` | 换手: `{row['换手率(%)']}%` | 量比: `{row['量比']}`")
            content = "\n".join(lines)
        return self.send_markdown("📈 14:30 尾盘选股雷达", content)
