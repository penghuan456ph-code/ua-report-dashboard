# Ads 日报钉钉日推

每天北京时间 10:30 推送 **UTC 前一天** 的 Ads 口径指标。

## 推送内容
- Yaahlan：花费、注册数、注册成本、LTV(0)/CAC-排大R
- Yaha：花费、注册数、注册成本、LTV(0)/CAC-排大R
- Yaha Day0 留存：仅推已跑完日期（`as_of-2`）。UTC 昨天的 Day0 留存尚未完整

## GitHub Secrets
- `DINGTALK_WEBHOOK`
- `DINGTALK_SECRET`
- `ADS_MCP_TOKEN`
- `ADS_USER_NAME`

## 本地试跑
```bash
export ADS_MCP_TOKEN='Bearer YOUR_TOKEN'
export ADS_USER_NAME='YOUR_ADS_USER'
export DINGTALK_WEBHOOK='https://oapi.dingtalk.com/robot/send?access_token=...'
export DINGTALK_SECRET='SEC...'
python3 scripts/push_ads_daily_dingtalk.py
```

只看文案、不发送：
```bash
DINGTALK_DRY_RUN=1 python3 scripts/push_ads_daily_dingtalk.py
```

Workflow：`.github/workflows/ads-daily-dingtalk.yml`  
也可在 GitHub Actions 里手动 Run workflow。
