# Bank Collection Management System

## Demo login credentials (development only)

Fictional users created by `cd data_seed && python -m seed.cli identity seed --demo-users`. They all share one development password
(`DEMO_USER_PASSWORD`, default below); running the seed again resets every demo user to it. **Never seed or use them outside development/test.** Sign in with the _User_ value as the username.

| User (username)                         | ID (external identity)     | Password     | Role                                              |
| --------------------------------------- | -------------------------- | ------------ | ------------------------------------------------- |
| `agent001`                            | `demo-agent001`          | `12345678` | Collection Agent (TEAM-001)                       |
| `agent002`                            | `demo-agent002`          | `12345678` | Collection Agent (TEAM-001)                       |
| `agent003`                            | `demo-agent003`          | `12345678` | Collection Agent (TEAM-002)                       |
| `supervisor001`                       | `demo-supervisor001`     | `12345678` | Collection Supervisor (TEAM-001)                  |
| `supervisor002`                       | `demo-supervisor002`     | `12345678` | Collection Supervisor (TEAM-002)                  |
| `manager001`                          | `demo-manager001`        | `12345678` | Collection Manager                                |
| `policyadmin001`                      | `demo-policyadmin001`    | `12345678` | Policy Administrator (creates / submits policies) |
| `policyapprover001`                   | `demo-policyapprover001` | `12345678` | Policy Approver (approves / rejects / activates)  |
| `since 08 Oct 2026 · 34 days           |                            |              |                                                   |
| Not passed to the collections team yet. |                            |              |                                                   |
| 07 Sept 202`                            | `demo-sysadmin001`       | `12345678` | System Administrator                              |
| `sysadmin002`                         | `demo-sysadmin002`       | `12345678` | System Administrator                              |
| `legal001`                            | `demo-legal001`          | `12345678` | Recovery / Legal Officer                          |
| `hardship001`                         | `demo-hardship001`       | `12345678` | Hardship Officer                                  |
| `auditor001`                          | `demo-auditor001`        | `12345678` | Compliance Auditor                                |
| `exec001`                             | `demo-exec001`           | `12345678` | Business Executive                                |

Notes

- The _ID_ is the identity stored in the token `sub`; IAM also assigns each user a UUID (see `GET /api/v1/me`).
- Maker-checker demo: sign in as `policyadmin001` to create and submit a policy, then as `policyapprover001` to approve and activate it. A user cannot approve their own submission.
- If you seeded with a different `DEMO_USER_PASSWORD`, that value applies instead.

## Banking simulator and Kafka integration (development / demo)

A fictional upstream bank (`services/banking-simulator-service`) commits customer, loan, repayment and payment facts; the Integration Service
(`services/integration-service`) publishes them through Kafka to Delinquency and then Collections, so a collection case appears in the supervisor's live queue
without anyone inserting it. Opt-in via `docker compose --profile demo up -d --build`. Start with `docs/banking-simulator-demo.md`.
