# Security Policy — OrgPulse

## Data Boundary

OrgPulse is developed and tested with synthetic fixtures and permissive
open-source (Apache/BSD) metadata only. Never commit, ingest, or transmit
employer or client metadata, PII, PHI, Salesforce tokens, `.sfdx/` or `.sf/`
auth files, SSH private keys, droplet IP addresses, or any credential.
Real org data has no place in this repository, its issues, or its logs.

## Transport: SSH-Tunneled Cloud Inference

GPU inference runs on a self-hosted AMD MI300X droplet reached over an
encrypted SSH local port forward (`ssh -L`) to `127.0.0.1:8000`, with vLLM
bound to loopback only and protected by a local API key. This is encrypted
cloud inference over SSH. It is **not** air-gapped, and must never be
described as air-gapped.

## XML and Code Safety

Metadata parsing enforces a 2 MB per-file size limit and uses `defusedxml`
to block XML external entity attacks (XXE / CWE-776). Untrusted metadata is
never executed.

## Prompt Injection Boundaries

Untrusted metadata is wrapped in strict delimiters before it reaches the
model. Model output must conform to a Pydantic JSON schema, and every cited
component, dependency path, and verbatim quote is checked deterministically
against the raw source files. Unsupported findings are flagged
`UNVERIFIED`.

## No Auto-Execution

OrgPulse never executes or auto-deploys generated Apex or metadata. Any
suggested change requires human review and the team's normal deployment
controls.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately through GitHub's private
vulnerability reporting on this repository once it is public, rather than
opening a public issue. Include the affected component, a synthetic-only
reproduction case, and the impact you observed. Do not include real org
data, tokens, keys, or IP addresses in any report. Maintainers will
acknowledge reports and coordinate fixes before public disclosure.
