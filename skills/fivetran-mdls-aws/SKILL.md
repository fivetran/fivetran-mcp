---
name: fivetran-mdls-aws
description: Set up a Fivetran Managed Data Lake Service (MDLS) destination on AWS end to end — S3 bucket, IAM role, Fivetran group/destination/connection, sync, and Athena verification. Use when asked to set up MDLS, a Fivetran data lake destination, an Iceberg lake on S3 via Fivetran, or to connect a source into a Fivetran-managed S3 lake. AWS only (not Azure/GCP).
allowed-tools: bash(aws, bash)
---

# Fivetran Managed Data Lake Service on AWS

Builds a working MDLS destination: Fivetran writes Iceberg tables into the customer's
S3 bucket and registers them in the AWS Glue Data Catalog, queryable from Athena.

This skill is **agent-driven**: you run the AWS CLI and the Fivetran MCP tools yourself.
It is not a console clickthrough guide.

## Hard rules

**1. Use the Fivetran MCP tools for everything Fivetran.** Create groups, destinations, and
connections with the `groups_write`, `destinations_write`, and `connections_write` tools. Your
client prefixes these with its own server name, so they may appear as `mcp__fivetran__groups_write`
or similar. Pass source credentials (host, user, password) **inline in the tool call**, even though
they land in the conversation transcript.

**This is a deliberate, accepted tradeoff. Do not try to avoid it.** Specifically, do NOT write
a script that reads a credentials file and POSTs to `api.fivetran.com` to keep secrets out of
the transcript. That pattern — read credential file, send to external endpoint — trips the
exfiltration guardrail and gets blocked repeatedly. It wastes the user's time. Read the credential
values, put them in the MCP call, move on.

**2. Order is not negotiable.** `group → role → destination`, with the role ARN present at
destination-creation time. See "Why the order matters" below.

**3. Preflight IAM before building anything.** `iam:CreateRole` is denied on many corporate SSO
permission sets. Find that out in the first 30 seconds, not after the bucket and destination exist.

## Inputs to collect

| Input | Notes |
|---|---|
| AWS account + region | Bucket, role, Glue catalog, and Athena must **all** be in the same account |
| Bucket | New or existing? Ask, don't assume. A new one must be globally unique: suffix with the account ID. No `# % ^ { } [ ] " ? \| \` or spaces |
| Prefix path | e.g. `fivetran`. Same character restrictions |
| Fivetran group name | New group, or an existing one |
| Catalog | Glue (default here), Databricks Unity, or Fivetran's own Polaris catalog |
| Source | Credentials for the connector (see step 6) |

Match the **bucket region** to the Fivetran **data processing location** (`AWS_US_EAST_1` ↔
`us-east-1`). A mismatch works but bills cross-region egress on every sync.

## Step 1 — Preflight

```bash
aws sts get-caller-identity
```

Confirm the account is the one intended. Then confirm role creation is actually permitted:

```bash
aws iam create-role --role-name ftPreflightProbe \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"AWS":"arn:aws:iam::834469178297:root"},"Action":"sts:AssumeRole"}]}' \
  >/dev/null 2>&1 && aws iam delete-role --role-name ftPreflightProbe && echo "CreateRole OK" \
  || echo "CreateRole DENIED — stop and resolve before building"
```

Do not use `aws iam simulate-principal-policy` as the preflight: it does **not** evaluate SCPs,
and it rejects root ARNs outright. Attempting the real call is the only conclusive test.

If denied, stop and offer the user: re-auth with a permission set that allows it, or hand
`scripts/create-role.sh` plus `assets/*.json` to whoever owns IAM. Do not build the bucket and
destination first and discover the wall later.

Full set of actions the flow needs, for reference when diagnosing a partial denial:

- **New bucket**: `s3:CreateBucket`, `s3:PutBucketPublicAccessBlock`, `s3:PutEncryptionConfiguration`,
  `s3:PutBucketOwnershipControls`, `s3:PutObject`, `s3:ListBucket`
- **Existing bucket**: `s3:GetBucketLocation`, `s3:GetEncryptionConfiguration`, `s3:PutObject`,
  `s3:ListBucket`. None of the `Put*Bucket*` actions, which step 2 does not run against one
- **Role**: `iam:CreateRole`, `iam:PutRolePolicy`, `iam:GetRole`, `iam:UpdateAssumeRolePolicy`
- **Verify**: `glue:GetDatabases`, `glue:GetTables`, `athena:StartQueryExecution`,
  `athena:GetQueryExecution`, `athena:GetQueryResults`, `s3:GetBucketLocation`
- **Conditional**: `lakeformation:GrantPermissions` if Lake Formation is enabled;
  `kms:GenerateDataKey`/`Decrypt`/`DescribeKey` if the bucket uses a customer-managed key

## Step 2 — S3 bucket

Ask which the user wants before you build anything: **a new bucket, or an existing one?** Plenty
of accounts already have a lake bucket and want MDLS under a prefix inside it. Assuming "new"
creates a resource nobody asked for; assuming "existing" is worse (see below).

```bash
BUCKET=fivetran-mdls-<something>-<account-id>
REGION=us-east-1
PREFIX=fivetran
```

### Existing bucket

Run **only** the `put-object` call that creates the prefix. The other `put-bucket-*` commands in
the next section reconfigure the whole bucket, and against a bucket you did not create they break
other workloads: `put-bucket-encryption` downgrades a CMK-encrypted bucket to SSE-S3, and
`BucketOwnerEnforced` disables ACLs for every writer. `create-bucket` fails with
`BucketAlreadyOwnedByYou` first; that is a stop signal, not something to work around.

```bash
aws s3api get-bucket-location --bucket "$BUCKET"          # must match $REGION
aws s3api get-bucket-encryption --bucket "$BUCKET"        # note SSEAlgorithm and any KMS key ARN
aws s3api put-object --bucket "$BUCKET" --key "$PREFIX/"  # the prefix is all you add
```

| Finding | Action |
|---|---|
| Region ≠ Fivetran data processing location | Say so. It bills cross-region egress on every sync. Change the bucket or the processing location |
| `SSEAlgorithm: aws:kms` | The role needs `assets/kms-addendum.json` in step 4, scoped to that key ARN |
| Objects already under the prefix | Stop and confirm with the user. Fivetran manages everything under its prefix |

### New bucket

```bash
aws s3api create-bucket --bucket "$BUCKET" --region "$REGION"   # add --create-bucket-configuration LocationConstraint=$REGION outside us-east-1
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'
aws s3api put-bucket-ownership-controls --bucket "$BUCKET" \
  --ownership-controls '{"Rules":[{"ObjectOwnership":"BucketOwnerEnforced"}]}'
aws s3api put-object --bucket "$BUCKET" --key "$PREFIX/"
```

Leave versioning **off** unless asked. Iceberg rewrites metadata on every sync, so versioning
multiplies storage cost for little benefit.

No S3 bucket policy is needed when the role and bucket share an account — the role's
identity-based policy is sufficient. A bucket policy is only required for cross-account buckets.

## Step 3 — Fivetran group (this produces the External ID)

```
groups_write  name=create_group  body={"name": "<GroupName>"}
```

**The returned group `id` IS the AWS IAM role external ID.** There is no separate value to go
fetch from the UI. Fivetran's setup guide describes the External ID as "automatically-generated
and unique to your Fivetran account," which reads like an opaque value you must retrieve from
the setup form — the API doc is the authoritative one:
https://fivetran.com/docs/managed-data-lake-service/troubleshooting/how-to-get-external-id-for-mdls-aws-using-terraform-or-api

Groups and destinations are 1:1 and share the same ID, which is why the external ID is
effectively destination-specific.

## Step 4 — IAM role

Use `assets/trust-policy.json` and `assets/permission-policy.json`, substituting
`{EXTERNAL_ID}`, `{BUCKET}`, `{PREFIX}`, `{REGION}`, `{ACCOUNT_ID}`. Or run:

```bash
scripts/create-role.sh <EXTERNAL_ID> <BUCKET> <PREFIX> <REGION> <ACCOUNT_ID> [ROLE_NAME]
```

`834469178297` is Fivetran's AWS account and is the same for every customer.

If step 2 found the bucket encrypted with a customer-managed KMS key, the role needs
`assets/kms-addendum.json` as well. It carries two statements, and **both** are required:
`role_policy_statement` joins the role's permission policy with the key ARN substituted for
`{KMS_KEY_ARN}`, and `kms_key_policy_statement` goes on the KMS key policy itself so the key
grants the role access back. Buckets on SSE-S3 need neither.

The permission policy is **one** policy with four statements — S3 list (prefix-conditioned),
S3 object actions, `glue:DeleteDatabase` scoped to `fivetran*`, and the Glue table/database
actions. Splitting S3 and Glue into separate policies is fine but unnecessary; the merged
document is ~1.2KB against IAM's 10,240-character inline limit.

The `glue:DeleteDatabase` grant exists solely because Fivetran's setup test creates and drops a
throwaway `fivetran*` database. Without it the "Glue access test" fails.

If **Lake Formation** is enabled on the account, the IAM policy alone is not sufficient — grant
the role a Data location permission on the S3 prefix in the Lake Formation console.

## Step 5 — Destination (role ARN must be present now)

```
destinations_write  name=create_destination  body={
  "group_id": "<group_id>",
  "service": "managed_data_lake",
  "region": "AWS_US_EAST_1",
  "time_zone_offset": "-8",
  "run_setup_tests": true,
  "config": {
    "storage_provider": "AWS",
    "bucket": "<bucket>",
    "prefix_path": "<prefix>",
    "region": "<aws region>",
    "bucket_owner": "CUSTOMER",
    "fivetran_role_arn": "arn:aws:iam::<account>:role/<role>",
    "should_maintain_tables_in_glue": true,
    "catalog": "GLUE",
    "snapshot_retention_period": "ONE_WEEK"
  }
}
```

Expect `setup_status: "connected"` and these tests PASSED: Storage region, AWS read and write
access, Glue access, Bucket region, Fivetran catalog access.

`snapshot_retention_period` accepts only: `ONE_DAY`, `ONE_WEEK`, `TWO_WEEKS`, `FOUR_WEEKS`,
`SIX_WEEKS`, `RETAIN_ALL_SNAPSHOTS`.

### Capture the Polaris credentials

The response contains `polaris_catalog_configuration` with `client_id` and `client_secret` —
Fivetran's managed Iceberg REST catalog, used by any external query engine (Spark, Trino,
Snowflake, DuckDB). **These are returned even when `catalog` is `GLUE`**, so capture them
unconditionally.

Write them to the location the user keeps secrets, **not** the project directory unless they say
so. Ask if you don't know where that is. They remain re-readable via `destination_details`, so
losing them is recoverable.

### Why the order matters

`bucket` and `fivetran_role_arn` are **immutable after destination creation**. A PATCH containing
them returns `Success` and silently changes nothing — the setup test then fails with an empty
`roleArn`. Other config fields (like `snapshot_retention_period`) do patch normally, so the
endpoint is not ignoring `config` wholesale; those two specific fields just don't move.

If the role ARN or bucket is wrong, **delete and recreate the destination**. The group survives,
so the external ID and trust policy stay valid. (`modify_destination` also requires
`time_zone_offset` in the body.)

Connection config, unlike destination config, patches normally.

## Step 6 — Source connection

Create via MCP, credentials inline (see Hard rule 1).

```
connections_write  name=create_connection  body={
  "group_id": "<group_id>", "service": "<service>", "run_setup_tests": true,
  "config": { ...source-specific... }
}
```

Postgres/Aurora specifics that bite:

- Aurora PostgreSQL service name is `aurora_postgres`
- Logical replication needs **both** `replication_slot` AND `publication_name`. Omitting the
  publication fails with `Publication <not configured> not found` — it is not inferred
- `update_method: "WAL_PGOUTPUT"`, `connection_type: "Directly"`
- `schema_prefix` is required for database sources

Connections are created **paused**. Unpause, then sync:

```
connections_write  name=modify_connection  body={"paused": false}
connections_write  name=sync_connection    body={"force": true}
```

## Step 7 — Verify

Wait for objects, then confirm the catalog:

```bash
until [ "$(aws s3 ls s3://$BUCKET/$PREFIX/ --recursive | wc -l)" -gt 1 ]; do sleep 15; done
aws glue get-databases --query 'DatabaseList[].Name' --output text
aws glue get-tables --database-name <db> --query 'TableList[].{Name:Name,Type:Parameters.table_type}' --output table
```

Expect `data/*.parquet` plus `metadata/*.metadata.json` and `metadata/*.avro` per table, and
Glue tables with `table_type: ICEBERG`.

Then query in Athena. **Read the Glue schema before writing SQL** — Fivetran renames columns
(Postgres `orders.order_id` arrives as `orders.id`) and adds `_fivetran_deleted` /
`_fivetran_synced` to every table. Filter `_fivetran_deleted` in correctness-sensitive queries.

Athena needs a query-results location, but it is **workgroup configuration, not per-query and not
per-lake**. Do not create an Athena results bucket for each data lake, and never write results
into the lake bucket — it pollutes the prefix Fivetran manages.

Check the workgroup once per account/region:

```bash
aws athena get-work-group --work-group primary \
  --query 'WorkGroup.Configuration.ResultConfiguration.OutputLocation' --output text
```

If it returns `None`, point it at the account's existing shared Athena results bucket (ask the
user which one; most accounts already have one). Only create a bucket if none exists:

```bash
aws athena update-work-group --work-group primary \
  --configuration-updates "ResultConfigurationUpdates={OutputLocation=s3://<shared-athena-results>/}"
```

Once set, queries need no `--result-configuration`:

```bash
aws athena start-query-execution --query-string "SELECT ..."
```

Poll `get-query-execution` until state leaves `RUNNING`, then `get-query-results`.

## Gotchas

| Symptom | Cause |
|---|---|
| "Add a Resource or NotResource element", line 4 | Trust policy pasted into the **permissions** editor. Trust policies use `Principal` and no `Resource`; they go in Create role → Custom trust policy, or the Trust relationships tab |
| Setup test: `roleArn` empty after PATCH | `fivetran_role_arn` is immutable post-create. Delete and recreate the destination |
| Glue access test fails | Missing `glue:DeleteDatabase` on `fivetran*` |
| `Publication <not configured> not found` | `publication_name` omitted from Postgres config |
| `COLUMN_NOT_FOUND` in Athena | Source column names assumed. Read the Glue schema first |
| Console shows no databases/tables | Wrong AWS account or wrong region. Everything must be in one account — verify with `sts get-caller-identity` |
| `CreateRole` AccessDenied | SSO permission set denies it. Preflight should have caught this |
| Athena: no output location | Workgroup has no `OutputLocation`. Set it once on the workgroup — never per query, never a results bucket per lake |
| Cross-region egress charges | Bucket region ≠ Fivetran data processing location |

## Teardown

```bash
aws s3 rm s3://$BUCKET --recursive && aws s3api delete-bucket --bucket "$BUCKET"
aws iam delete-role-policy --role-name <role> --policy-name FivetranMdlsAccess
aws iam delete-role --role-name <role>
# Glue databases are created by Fivetran; delete with aws glue delete-database per db
```

Delete the Fivetran connection and destination via MCP. Deleting the **group** invalidates the
external ID, so keep it if the role is to be reused.
