# Skills

> **These skills work with the [Fivetran remote MCP server](https://fivetran.com/docs/mcp-server), now in public preview, as well as the local MCP server in this repository.** We host the remote MCP server for you at `https://api.fivetran.com/mcp`. You sign in through your browser, so there are no API keys to mint, store, or rotate, and every request runs as the person who signed in, with their own Fivetran permissions. An account administrator enables it and sets how far AI clients can go.

This folder holds [Agent Skills](https://agentskills.io) for working with Fivetran. Each subdirectory is one skill: a `SKILL.md` plus any scripts and assets it needs.

| Skill | What it does |
|---|---|
| [fivetran-account-info](./fivetran-account-info/) | A quick overview of the connected Fivetran account. |
| [fivetran-mdls-aws](./fivetran-mdls-aws/) | Set up a Managed Data Lake Service destination on AWS end to end: S3 bucket, IAM role, group, destination, source connection, and Athena verification. |
| [lakehouse-explorer](./lakehouse-explorer/) | Explore and query a Managed Data Lake Service lake through its Polaris catalog and Iceberg tables. |
| [ad-performance-analysis](./ad-performance-analysis/) | Cross-channel ad performance from Google, Facebook, and Microsoft Ads data in your warehouse. |
| [customer-support-analysis](./customer-support-analysis/) | Zendesk ticket volume, trends, and first-response analysis. |
| [marketing-automation-analysis](./marketing-automation-analysis/) | Marketo marketing automation analysis. |
| [sales-pipeline-analysis](./sales-pipeline-analysis/) | HubSpot deal stages, pipeline, and funnel analysis. |
| [store-performance-analysis](./store-performance-analysis/) | Shopify GMV, net revenue, AOV, order count, and repeat customer rate. |

Each skill's `allowed-tools` frontmatter names what it runs. Several drive a warehouse CLI (`bq`, `snow`, `databricks`) or `python3` and need a client with a shell; `fivetran-account-info` uses only the Fivetran MCP tools and runs anywhere.

## How they reach your client

The server serves this folder over the [Skills over MCP extension](https://skills.extensions.modelcontextprotocol.io/specification/beta/skills). A client that supports the extension discovers the skills on connecting and offers them to you, typically as `/fivetran:<skill name>`, after asking you to approve each one. There is nothing to install.

Support for the extension is in beta. [Claude Code, claude.ai, and VS Code](https://github.com/modelcontextprotocol/ext-skills/blob/main/docs/implementations.md) have it today; other clients do not yet. In a client without it, copy the skill directory into your project or your home directory instead:

```bash
mkdir -p .claude/skills
cp -r skills/fivetran-account-info .claude/skills/
```

## Where they come from

`fivetran-mdls-aws` is authored here. The rest are vendored from [fivetran/skills](https://github.com/fivetran/skills) at the commit pinned in [`skills_upstream.json`](../skills_upstream.json), which also lists which directories are vendored.

Do not hand-edit a vendored skill. The next sync overwrites it, and CI fails in the meantime. Send the change upstream, then:

```bash
python sync_skills.py --update   # move the pin to upstream HEAD and copy
python sync_skills.py --check    # what CI runs
```

Vendoring rather than using a submodule keeps the files committed here, because the wheel packages whatever is in this folder at build time. A build with an uninitialized submodule would ship a server with an empty catalog and no error.

## Writing one

The layout follows the [Agent Skills specification](https://agentskills.io/specification): a directory whose name matches the `name` in its `SKILL.md` frontmatter, which must also carry a `description`. Supporting files sit anywhere beneath it and are referenced by relative path.

Two things to weigh, because a skill served from the remote server reaches clients the local server never sees:

**Declare what the skill runs.** A skill that shells out needs `allowed-tools` frontmatter naming the binaries, for example `allowed-tools: bash(aws, python3)`. A client reads that before offering the skill, and a host that cannot execute anything can skip it rather than start something it cannot finish. A skill that only drives the Fivetran MCP tools needs no `allowed-tools` and runs anywhere the server is reachable.

**Keep secrets out of the files.** Everything in a skill directory is served to any client that can reach the server, and the manifest lists every file by name, size, and digest.

Nothing needs registering. The server walks this folder at startup, so a new directory is served on the next restart.
