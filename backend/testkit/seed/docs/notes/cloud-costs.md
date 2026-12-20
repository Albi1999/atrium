# Cloud cost forecast (draft)

Planned monthly compute budget: 50,000 EUR. Current run rate: 56,000 EUR (12% over plan).
Main driver: GPU nodes for the recommendation model retraining, running daily instead of weekly.
Proposed fix: move retraining to a weekly schedule and use spot instances (estimated saving 7,500 EUR/month).
