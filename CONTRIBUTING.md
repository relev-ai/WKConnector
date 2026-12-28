# Contributing to wkconnector

Thanks for your interest in improving `wkconnector`. This document explains how to
get a change merged.

## Reporting bugs

- Check [existing issues](https://github.com/relev-ai/wkconnector/issues) first.
- Open a new issue using the **Bug report** template. Include:
  - wkconnector version (`docker inspect ghcr.io/relev-ai/wkconnector:latest` or `wkconnect --version`).
  - Exact command line / docker-compose snippet you ran (with the API key redacted).
  - Actual vs. expected behaviour.
  - Logs with `--verbose` or `WK_LOG_LEVEL=debug` if applicable.

For anything **security-related**, do not open a public issue \u2014 follow
[`SECURITY.md`](SECURITY.md) instead.

## Suggesting features

Open a **Feature request** issue. Small features usually ship within a release.
Larger ones get an entry in the roadmap and may need a short design discussion first.

## Making a change

1. Fork the repo and create a branch off `main`:
   ```bash
   git checkout -b feat/short-description   # or fix/, chore/, docs/
   ```
2. Keep commits focused. Use [Conventional Commits](https://www.conventionalcommits.org/):
   `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `perf:`.
3. Add tests for any behaviour change. `pytest` must be green locally:
   ```bash
   python -m pytest tests/ -v
   ```
4. Update the README if user-facing behaviour or configuration changes.
5. Open a pull request. Fill in the template. Small PRs merge faster.

## Review checklist

- [ ] CI green on all supported Python versions
- [ ] No new dependencies without a justification comment
- [ ] Backwards-compatible CLI / env-var semantics, or breaking change documented
- [ ] Tests cover the new behaviour (happy path + at least one failure mode)

## Cutting a release

Maintainers only. Releases are cut by tagging `vX.Y.Z` on `main` and creating a
GitHub release from that tag. The `Publish` workflow builds the multi-arch image
and pushes it to `ghcr.io/relev-ai/wkconnector`.
