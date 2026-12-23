> **Editor's Note:** Legacy software vendors are taxing outside AI agents. Customers are moving read-heavy data into usage-priced databases instead.

## 1. SaaS "AI Tolls" Are Pushing Enterprise Data Into Analytical Databases

**Beat**: MARKETS & FINANCE

**Arc**: Enterprise Agent Economics

**By the Numbers**
- `~$500M` — ClickHouse annualized revenue
- `20:1` — Agent read-to-write ratio
- `1¢–10¢` — Salesforce per-action agent fee

**What's the TL;DR**
Update: ClickHouse is nearing $500M in yearly revenue at a $25B value. Databricks passed $8B, and Snowflake grew 45%. Teams copy data out of old SaaS apps so AI agents can read it without paying fees.

**Why It Matters**
Enterprise agents mostly read data instead of writing it back. If your product builds on SaaS platforms, store a local read copy first. Assuming cheap, open live calls into Salesforce or Workday is a risky bet.

**Pull Quote**
"We didn't find [Workday's] in-platform agents that useful." — Jaspreet Singh, CEO of Druva

**More Details**
Big software vendors want to charge for outside AI traffic. ServiceNow already bills extra for outside tool access, and Workday plans to follow. Salesforce plans to charge 1¢ to 10¢ per agent action after dropping fees on human tools.

That fee model clashes with how agents actually work. Arcade.dev, a 30-person startup, dropped HubSpot to run Claude Code agents on ClickHouse. Its customer agents run nearly 20 reads for each write. Copying records into a usage-priced database cuts fees and lets one agent query three apps at once.

Still, old vendors are not being ripped out yet. ServiceNow President Amit Zavery said customers have moved data with connectors for years. ClickHouse also has lower margins than classic SaaS, and much of its growth comes from logs like OpenAI's servers.

**Sources**
1. [The Information — Salesforce AI Toll Could Be a Gift to Database Providers](https://www.theinformation.com/newsletters/applied-ai/salesforce-ai-toll-gift-database-providers) — Reporting

**Housekeeping**
Two smaller consumer notes are left out of this main story (keep for an In Brief rail): 6.1% of U.S. households paid for an AI subscription in November ([a16z](https://www.a16z.news/p/charts-of-the-break-peering-into)), and Google began testing ads inside AI search answers ([Wall Street Journal](https://www.wsj.com/tech/ai/googles-ai-powered-answers-are-squeezing-its-cash-cow-ad-business-45cd1bc1)).
