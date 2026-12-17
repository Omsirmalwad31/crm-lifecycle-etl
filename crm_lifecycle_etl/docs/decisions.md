# Decisions and Assumptions

## Assumptions

- **Fixed run date:** `2026-11-16` is passed explicitly to every date calculation.
- **Deduplication:** Email is the person identifier. The first lead row using an email is canonical; later duplicate-email rows and their child records are attached to that lead ID.
- **Renewal window:** 90 days. Contracts that expired in the previous 365 days are win-back candidates; older expiries are dormant/reactivation.
- **SQL threshold:** 60 points, with Qualified/Converted CRM status accepted as SQL intent even if score is lower.
- **Ticket priority:** Open, Pending or Escalated is open; Escalated or High severity is P1. Other open tickets are P2.
- **Quarantine:** Missing/invalid lead email, invalid lead date/country, future activity dates, duplicate child IDs, invalid child dates and orphan references are rejected rather than silently deleted.

## Data quality trade-offs

The pipeline normalizes common country variants, currency values and dates. A phone shorter than seven or longer than fifteen digits is removed from the clean lead record but does not discard an otherwise usable lead. Source-system IDs are preserved as primary keys. Duplicate child IDs keep the first valid row and quarantine later copies.

## Business questions

1. **Renewal window:** Is 90 days acceptable, or should customers at 30/60/120 days be handled differently? Confirm with Customer Success and Renewals.
2. **SQL threshold:** Does SQL mean score >=60 or should form submits, demos and sales status map directly? Ask Sales Operations.
3. **Ticket precedence:** Should only Escalated tickets interrupt renewals/account management, or should every open ticket route to Service? Ask Service leadership.

## With more time

I would add incremental extracts and watermarks, a configuration table for lifecycle thresholds and team routing, and daily lead snapshots to show stage movement. I would also add fuzzy company/person matching and stronger data-quality tests for all bad-source combinations.
