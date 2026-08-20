---
name: a-share-1430-tail-screener
version: 1.0.0
description: A-share 14:30 Tail Trading Screener with Tencent Realtime Snapshot + Tushare Historical Data + SQLite Database + WeCom Push + Streamlit Web UI + macOS Launchd Scheduler.
author: Gemini
tags: [stock, quant, a-share, screener, trading-strategy, tushare, streamlit]
---

# A-share 14:30 尾盘博弈选股系统 Skill

## 1. 核心战法与底层逻辑
- **核心逻辑**：规避早盘拉高诱多与冲高回落风险。在 **14:30 - 15:00** 尾盘定型期选择全天资金持续活跃、无日内套牢盘的强势股，博弈次日早盘冲高溢价。
- **选股漏斗 (5 级量价过滤)**：
  1. **市场板块**：沪深主板非 ST 股（排除科创板/创业板/北交所/ST/退市风险股）。
  2. **总市值**：50 亿 ～ 500 亿元（规避微盘股流动性风险与大盘股缺乏弹性）。
  3. **实时换手率**：5.0% ～ 10.0%（活跃资金进场，不过热）。
  4. **实时量比**：>= 1.0（日内量能持续放大）。
  5. **当日实时涨幅**：3.0% ～ 5.0%（处于蓄势进攻区间，非直接涨停封死）。
  6. **历史股性交叉验证**：过去 20 个交易日内至少出现过 1 次涨停（具备主力拉升基因）。
- **实盘铁律**：次日早盘冲高无条件清仓（唯二例外：缩量涨停、一字涨停）。无符合形态标的坚决空仓！

## 2. 架构设计与技术栈
- **实时行情通道**：腾讯财经高速接口（批量并发拉取全市场实时量价比）。
- **历史数据验证**：Tushare Pro API。
- **本地存储引擎**：SQLite (`stock_history.db`)。
- **定时调度引擎**：macOS 原生 `launchd`（周一至周五 14:30 准时触发）。
- **可视化控制台**：Streamlit（端口 8501）。
- **报警通知渠道**：企业微信群机器人 Webhook（Markdown 格式）。
