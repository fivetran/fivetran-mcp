# Available actions

Generated from the OpenAPI spec by `split_openapi_by_endpoint.py`. Each row is a valid `resource:action` token you can use in `DISALLOWED_ACTIONS`.

`DISALLOWED_ACTIONS` also accepts a 3-part `resource:action:endpoint_name` form (e.g. `connections:write:sync_connection`) to deny one specific endpoint. The endpoint must belong to that exact `resource:action` pair. Discoverable endpoint names come from `list_endpoints`.

| resource:action | tool | endpoints |
|-----------------|------|-----------|
| account:read | `account_read` | 1 |
| check:read | `check_read` | 1 |
| connections:delete | `connections_delete` | 4 |
| connections:read | `connections_read` | 13 |
| connections:write | `connections_write` | 19 |
| connector-sdk:delete | `connector_sdk_delete` | 1 |
| connector-sdk:read | `connector_sdk_read` | 3 |
| connector-sdk:write | `connector_sdk_write` | 2 |
| destinations:delete | `destinations_delete` | 3 |
| destinations:read | `destinations_read` | 6 |
| destinations:write | `destinations_write` | 5 |
| external-logging:delete | `external_logging_delete` | 2 |
| external-logging:read | `external_logging_read` | 3 |
| external-logging:write | `external_logging_write` | 6 |
| external-secrets-managers:delete | `external_secrets_managers_delete` | 1 |
| external-secrets-managers:read | `external_secrets_managers_read` | 3 |
| external-secrets-managers:write | `external_secrets_managers_write` | 2 |
| external-secrets-managers-entities:read | `external_secrets_managers_entities_read` | 1 |
| groups:delete | `groups_delete` | 2 |
| groups:read | `groups_read` | 6 |
| groups:write | `groups_write` | 3 |
| hvr:write | `hvr_write` | 1 |
| hybrid-deployment-agents:delete | `hybrid_deployment_agents_delete` | 1 |
| hybrid-deployment-agents:read | `hybrid_deployment_agents_read` | 2 |
| hybrid-deployment-agents:write | `hybrid_deployment_agents_write` | 3 |
| metadata:read | `metadata_read` | 4 |
| private-links:delete | `private_links_delete` | 1 |
| private-links:read | `private_links_read` | 2 |
| private-links:write | `private_links_write` | 2 |
| proxy:delete | `proxy_delete` | 1 |
| proxy:read | `proxy_read` | 3 |
| proxy:write | `proxy_write` | 2 |
| public:read | `public_read` | 1 |
| roles:read | `roles_read` | 1 |
| system-keys:delete | `system_keys_delete` | 1 |
| system-keys:read | `system_keys_read` | 2 |
| system-keys:write | `system_keys_write` | 3 |
| teams:delete | `teams_delete` | 5 |
| teams:read | `teams_read` | 8 |
| teams:write | `teams_write` | 8 |
| transformation-projects:delete | `transformation_projects_delete` | 1 |
| transformation-projects:read | `transformation_projects_read` | 2 |
| transformation-projects:write | `transformation_projects_write` | 3 |
| transformations:delete | `transformations_delete` | 1 |
| transformations:read | `transformations_read` | 4 |
| transformations:write | `transformations_write` | 5 |
| users:delete | `users_delete` | 5 |
| users:read | `users_read` | 8 |
| users:write | `users_write` | 8 |
| webhooks:delete | `webhooks_delete` | 1 |
| webhooks:read | `webhooks_read` | 2 |
| webhooks:write | `webhooks_write` | 4 |
