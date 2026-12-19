# PriML Oscillator campaign

Use PriML's native Oscillator substrate as the research workload. The native
substrate owns experiment execution, configuration, and numerical metrics.
Sagent owns hypothesis selection and coordination; Trackinizer owns the native
research records and evidence graph.

The verified campaign context and native candidate catalog are provided inline
by the harness. Give the same context to every child; do not spend the run
rereading it or rediscovering repository paths. Do not download packages.

--- verified campaign context ---
{{CAMPAIGN_CONTEXT_CONTENT}}
--- end verified campaign context ---
Use the exact preflighted Trax executable `{{TRAX_EXECUTABLE}}` and the exact
Trackinizer skills listed by the harness. Do not resolve `trax` through PATH,
run an unrelated Python module, or use another graph.

Use the catalog as the starting search space. Inspect the graph and select a
parent recipe, then propose a real child change with a prediction. Implement
the child in the assigned PriML workspace using native Configgle/PriML typed
configuration or code. Run it through the native PriML launcher
`{{PRIML_RESULT_RUNNER}}` with the dotted child factory, any `--override` values,
and `--result-output` pointing to a unique output JSON path.
Record the parent, exact source revision, proposed change, command, complete
output path, native result, and failure details. Do not invent metrics.

Do not merely repeat an existing recipe under a new seed and call that a new
idea. A seed or offset may be used as a matched replication after a meaningful
candidate change, but the change and its parent must be recorded first. Do not
invent Configgle fields or bypass PriML's typed configuration.

The run is bounded. Start useful work promptly, keep the swarm active while
time remains, and stop launching work early enough to drain active processes
and record their terminal states. Preserve exact logs and errors for failed or
partial native attempts.
