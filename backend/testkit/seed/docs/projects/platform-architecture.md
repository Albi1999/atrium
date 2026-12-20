# Platform architecture notes

The platform runs on Kubernetes with one cluster per region. Ingestion uses Kafka with
24 partitions per topic. The payment service retries failed charges 3 times with
exponential backoff (2s, 4s, 8s); test_payment_retry covers this behaviour.

Observability: OpenTelemetry traces exported to Tempo, metrics in Prometheus.
