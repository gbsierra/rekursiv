# Benchmark core

`benchmarks.core` contains the domain-neutral building blocks shared by every
benchmark family. It owns benchmark definitions, panel and case manifests,
provenance, acquisition verification, execution contracts, normalized results,
reports, and benchmark validation.

It must not import campaign runtimes or a concrete benchmark family. Campaigns
and evals may compose benchmark definitions, while WeSearch, Sagent, and
Trackinizer benchmark packages depend on this package for their common
contracts.

Large datasets, indexes, traces, and run outputs remain outside Git. Core only
declares and verifies them; it never downloads data implicitly.
