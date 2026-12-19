# Prompt profiles

Prompt profiles are versioned compositions of reusable prompt blocks. Blocks
have a stable `id` and a kind: `policy`, `topology`, `role`, `integration`, or
`extension`. A profile supplies proven defaults; an eval may add
domain-specific prompts after the profile without editing the defaults.

Keep prompt meaning stable within a profile version. Create `v2` for a changed
default so existing evals remain reproducible. The runtime records the selected
profile and the rendered prompt hash in the receipt.

Prompt profiles contain campaign/eval policy. Native tool procedures remain
owned by the native repository's skills and are not reimplemented here.

Role blocks are optional. A profile may add roles such as a lead scientist,
experimenter, critic, verifier, auditor, or synthesizer. Existing evals should
not adopt a role block until its rendered behavior is compared with the
current campaign prompt.
