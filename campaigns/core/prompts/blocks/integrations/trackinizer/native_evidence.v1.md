# Reusable native-evidence contract

Use the native tools and record types supplied by the campaign. Do not replace
the native graph with SQL, an export, or a private JSON graph.

When a campaign is running through KnowOp, use KnowOp's authenticated
Trackinizer tool surface (`KnowOp trax.read`/`KnowOp trax.write`) for graph
reads and writes. Do not invoke a local `trax` executable from a worker and do
not assume that `http://127.0.0.1` names the operator's graph: on a remote
KnowOp host, loopback names that host. A direct CLI is allowed only when the
campaign runtime explicitly declares a routable endpoint and its preflight
proves the endpoint, profile, and graph identity from that same execution
environment. If the native tool surface or declared endpoint is unavailable,
record the access failure and stop that branch rather than writing to an
unverified graph.

For every attempted unit of work, record the hypothesis, exact command or
recipe, configuration, output location, metrics, and terminal status. Create a
new native record for a new attempt; never silently resume an old attempt.
Query the updated native records before selecting follow-up work. Never invent
metrics or mark an attempt complete before its native process has exited.

The live `trax <kind> help` output is authoritative for writable fields. Do not
transfer fields between inquiry kinds or infer fields from prose. In particular,
an Experiment has no `validation` field: put the success condition in its
description/config, and put observed results in outcome/metrics.

Use the native field form when creating or updating records:
`trax experiment title to "..." description to "..."`; do not pass a local
candidate name as a positional argument (for example, `trax experiment
iter-00-baseline`). A failed record command is not evidence of a failed
experiment: correct the command, preserve the error in the session, and then
create the record before submitting work.
