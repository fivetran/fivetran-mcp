# Skills

This folder holds [Agent Skills](https://agentskills.io) for working with the Fivetran MCP server. Each subdirectory is one skill: a `SKILL.md` plus any scripts and assets it needs.

- **[fivetran-mdls-aws](./fivetran-mdls-aws/)**. Set up a Fivetran Managed Data Lake Service destination on AWS end to end: S3 bucket, IAM role, group, destination, source connection, and Athena verification.

To use one, copy its directory into `.claude/skills/` in your project, or into `~/.claude/skills/` to make it available everywhere:

```bash
mkdir -p .claude/skills
cp -r skills/fivetran-mdls-aws .claude/skills/
```

This folder is a temporary location. The layout follows the Agent Skills specification, which is the format the [Skills over MCP extension](https://skills.extensions.modelcontextprotocol.io/specification/beta/skills) serves. Once the Python MCP SDK supports that extension, the server will serve these skills directly to any connected client and they will no longer need to live here for copying.
