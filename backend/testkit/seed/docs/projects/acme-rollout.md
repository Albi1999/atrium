# ACME production rollout

Owner: Alex Rivera. Customer contact: Priya Shah (ACME).

## Scope
Roll out the Northwind analytics platform to ACME's 3 production regions (eu-west, eu-central, us-east).

## Constraints
- Audit logs must be retained for 90 days (ACME compliance requirement).
- Maximum allowed downtime per region: 15 minutes.
- The contract value is 240k EUR per year; a two-week slip triggers a 5% penalty.

## Rollback plan
Blue/green deployment. Rollback is a DNS switch back to the blue stack and takes about 4 minutes.
