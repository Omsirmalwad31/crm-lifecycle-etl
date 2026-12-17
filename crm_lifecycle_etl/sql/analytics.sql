-- 1. Leads in each lifecycle stage
SELECT lifecycle_stage, COUNT(*) AS lead_count
FROM routes
GROUP BY lifecycle_stage
ORDER BY lead_count DESC, lifecycle_stage;

-- 2. Workload by team and priority
SELECT team, priority, COUNT(*) AS lead_count
FROM routes
GROUP BY team, priority
ORDER BY team, priority;

-- 3. Customer lifetime value in the renewal window (today to 90 days)
SELECT COALESCE(SUM(CASE
    WHEN contract_end_date BETWEEN '2026-11-16' AND '2027-02-14'
    THEN amount ELSE 0 END), 0) AS renewal_window_ltv
FROM (
    SELECT o.lead_id,
           MAX(o.contract_end_date) AS latest_contract_end,
           COALESCE((SELECT SUM(o2.amount) FROM orders o2 WHERE o2.lead_id = o.lead_id), 0) AS amount
    FROM orders o
    GROUP BY o.lead_id
) customer_contract
WHERE latest_contract_end BETWEEN '2026-11-16' AND '2027-02-14';

-- 4. Source share of SQL-or-better leads
SELECT l.source,
       COUNT(*) AS total_leads,
       SUM(CASE WHEN r.lifecycle_stage IN ('SQL','Opportunity','Customer - Active','Customer - Onboarding','Renewal','Win-back') THEN 1 ELSE 0 END) AS sql_or_better,
       ROUND(100.0 * SUM(CASE WHEN r.lifecycle_stage IN ('SQL','Opportunity','Customer - Active','Customer - Onboarding','Renewal','Win-back') THEN 1 ELSE 0 END) / COUNT(*), 2) AS sql_or_better_pct
FROM leads l
JOIN routes r ON r.lead_id = l.lead_id
GROUP BY l.source
ORDER BY sql_or_better_pct DESC, l.source;

-- 5. Customers with a high-severity open ticket, ranked by value
SELECT l.lead_id,
       l.company,
       COALESCE(SUM(o.amount), 0) AS customer_value,
       SUM(CASE WHEN t.status <> 'Closed' AND t.severity = 'High' THEN 1 ELSE 0 END) AS high_open_ticket_count
FROM leads l
JOIN tickets t ON t.lead_id = l.lead_id
LEFT JOIN orders o ON o.lead_id = l.lead_id
WHERE t.status <> 'Closed' AND t.severity = 'High'
GROUP BY l.lead_id, l.company
ORDER BY customer_value DESC, l.lead_id;

-- Sample results with today=2026-11-16
-- 1. Dormant 83; MQL 31; SQL 26; Customer - Active 24; Opportunity 23;
--    Service 17; Lost 15; Win-back 13; Renewal 8.
-- 2. Account Management P3 24; Enterprise Sales P2 11; Inside Sales P2 38;
--    Marketing Nurture P3 31/P4 81; Reactivation P4 17; Renewals P1 8;
--    Service P1 7/P2 10; Win-back P2 13.
-- 3. Renewal-window lifetime value: 423000.
-- 4. Trade Show 50.00%; Referral 47.06%; Paid Search 41.18%; Webinar 41.18%;
--    Website 37.50%; Partner 33.33%; Outbound 25.00%.
-- 5. L0118 (Pioneer Finance 91) 120000; L0139 (Apex Foods 36) 60000;
--    L0175 (Summit Labs 79) 60000; L0228 (Apex Health 48) 24000;
--    L0133 (Cedar Studio 72) 12000; L0037 (Pioneer Logistics 58) 5000;
--    L0123 (North Finance 65) 5000.
