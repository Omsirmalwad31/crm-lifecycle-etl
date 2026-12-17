# Lifecycle Design

The pipeline uses `2026-11-16` as “today” and each lead receives exactly one route.

| Stage | Entry condition | Owning team |
|---|---|---|
| Service | A customer lead has an open, pending or escalated ticket. A high-severity open ticket also qualifies. | Service |
| Renewal | The lead has a latest contract end date in the next 90 days. | Renewals |
| Win-back | A lead was a customer but its contract expired within the previous 365 days. | Win-back |
| Customer - Active | The lead has an order with a contract end date at least one day after today and is outside the renewal window. | Account Management |
| Customer - Onboarding | An opportunity is Closed Won, but no order has been loaded yet. | Customer Success (Onboarding) |
| Opportunity | An opportunity is open and no stronger customer or ticket condition applies. | Enterprise Sales for accounts with 1,000+ employees or opportunities of $50,000+; otherwise Inside Sales |
| SQL | Lead score is at least 60, or CRM status is Qualified/Converted with no open opportunity or customer record. | Enterprise Sales for enterprise criteria; otherwise Inside Sales |
| MQL | Lead score is 30–59. | Marketing Nurture |
| Lost | Opportunity is Closed Lost, or CRM status is Lost. | Reactivation |
| Dormant | No recent evidence: low score, Disqualified status, or expired customer over 365 days ago. | Reactivation or Marketing Nurture for generic inactivity |

## Routing priority

1. Open/escalated/high-severity support tickets take precedence over commercial activity.
2. Renewals and recent wins/losses take precedence over lead-scoring.
3. Active customers take precedence over any historic opportunity.
4. Open opportunities precede lead status and scoring.
5. SQL precedes MQL; MQL precedes Dormant/Lost/Reactivation.

This precedence is deliberately conservative: a customer with a support problem should not receive sales nurturing, and an active customer should not be reworked as a prospect.

## Lead scoring

Activity weights are: demo request 20, meeting 15, call 10, form submit 8, email open 3, web visit 2. Scores are capped at 100. Only activities dated on or before the fixed run date contribute. The score is evidence-based, with direct buying signals worth more than passive touches.
