GRANT SELECT ON ALL TABLES IN SCHEMA delinquency TO delinquency_runtime;
GRANT INSERT,UPDATE ON delinquency.account_delinquency_state,delinquency.processed_events,delinquency.event_consumer_state TO delinquency_runtime;
GRANT INSERT ON delinquency.delinquency_history,delinquency.delinquency_audit_logs,delinquency.event_outbox,delinquency.outbox_acknowledgements TO delinquency_runtime;
GRANT INSERT,DELETE ON delinquency.reconciliation_runs TO delinquency_runtime;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA delinquency TO delinquency_runtime;
