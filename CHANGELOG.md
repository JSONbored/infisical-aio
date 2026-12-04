# Changelog

All notable changes to this project will be documented in this file.

## v0.167.22-aio.2 - 2026-12-04

### Fixes

- Patch vulnerable Node packages bundled in the upstream image (#103)

## v0.167.22-aio.1 - 2026-12-04

### Maintenance

- Bump infisical to v0.167.22 (#101)

## v0.167.20-aio.1 - 2026-12-03

### Maintenance

- Update upstream pins for infisical-aio (#99)

## v0.167.17-aio.3 - 2026-11-29

### Features

- Generate every Infisical setting, including admin-overridable ones and split schemas

## v0.167.17-aio.2 - 2026-11-28

### Build

- Move to the shared aio-base s6-overlay 3.2.3.2

## v0.167.17-aio.1 - 2026-11-28

### Maintenance

- Update upstream pins for infisical-aio (#88)

- Bump infisical to v0.167.17 (#92)

## v0.167.14-aio.1 - 2026-11-24

### Maintenance

- Update upstream pins for infisical-aio (#88)

## v0.161.1-aio.1 - 2026-06-18

### Maintenance

- Bump infisical to v0.161.1 (#82)

### Refactors

- Use the shared aio-base s6 overlay (#83)

## v0.161.0-aio.2 - 2026-06-17

### Maintenance

- Bump mailpit to v1.30.2 (#80)

## v0.161.0-aio.1 - 2026-06-12

### Maintenance

- Bump infisical to v0.160.11 (#75)

- Bump infisical to v0.161.0 (#77)

## v0.160.11-aio.1 - 2026-06-12

### Maintenance

- Bump infisical to v0.160.11 (#75)

## v0.160.10-aio.1 - 2026-06-02

### Maintenance

- Refresh fleet manifest contract

- Bump infisical to v0.160.10

### Tests

- Use shared app test helpers

## v0.160.9-aio.1 - 2026-05-31

### Maintenance

- Update upstream pins for infisical-aio

## v0.160.7-aio.1 - 2026-05-28

### Maintenance

- Bump infisical to v0.160.7

## v0.160.5-aio.1 - 2026-05-26

### Dependency Updates

- Update infisical to v0.160.5

## v0.160.4-aio.2 - 2026-05-26

### Fixes

- Use valid CA security category

## v0.160.4-aio.1 - 2026-05-21

### Dependency Updates

- Bump infisical to v0.160.4

## v0.160.3-aio.2 - 2026-05-21

### Fixes

- Fail bootstrap helper on pre-bootstrapped instance

- Make Mailpit UI host port opt-in

- Validate major before reusing internal cluster

## v0.160.3-aio.1 - 2026-05-21

### Maintenance

- Bump infisical to v0.160.3

## v0.160.1-aio.1 - 2026-05-19

### Maintenance

- Bump infisical to v0.160.1

## v0.160.0-aio.1 - 2026-05-19

### Maintenance

- Bump infisical to v0.160.0

## v0.159.28-aio.1 - 2026-05-17

### Maintenance

- Update upstream pins for infisical-aio (#46)

## v0.159.25-aio.1 - 2026-05-05

### Build

- Harden apt package installs

### CI

- Use shared AIO build workflow
- Centralize release workflows
- Repin shared workflow ref
- Centralize workflow drift checks
- Repin caller workflows
- Pin shared validation policy
- Use shared AIO workflows
- Sync workflow path filters
- Sync catalog publication state
- Pin publish helper workflow fix
- Pin next-wave aio-fleet workflows
- Pin Docker Hub primary workflow
- Pin control-plane workflow foundation

### Dependency Updates

- Bump Infisical to v0.159.22

### Documentation

- Document central app test dependencies

### Features

- Expose manual publish targets

### Fixes

- Sync shared validation and trunk cleanup
- Sync release shim path fallback

### Maintenance

- Sync shared repository boilerplate
- Move shared automation to aio-fleet
- Declare aio-fleet ownership
- Bump infisical to v0.159.25

### Refactors

- Use shared derived repo validation
- Use shared release helper shim
- Remove legacy shared contract tests

### Tests

- Repin workflow expectation
- Run shared metadata validation

## v0.159.16-aio.2 - 2026-04-25

### CI

- Optimize pytest gating and Trunk uploads
- Preserve changelog history and publish release commits
- Capture integration diagnostics on pytest failure
- Remove automation flag and align publish flow
- Centralize trunk config and gate release tags
- Accept squash release titles
- Pin package tags to release targets
- Fetch history for release tag lookup
- Consolidate pytest workflow steps

### Dependency Updates

- Update pytest and trunk analytics uploader

### Fixes

- Derive template changes from changelog
- Add security category to infisical xml
- Make derived repo validator portable
- Use workflow file selector for CI checks
- Classify local action changes
- Fail fast on init errors

### Other Changes

- Refactor CI and release automation for pytest validation
- Merge branch 'main' into codex/release-target-immutability

### Tests

- Use docker volumes for runtime persistence
- Cover action and container contracts
- Split extended matrix cases

## v0.159.16-aio.1 - 2026-04-21

### Documentation

- Add banner star history and security metadata

### Features

- Expose metrics port and CA cert knob

### Fixes

- Pin bundled database and redis support line
- Harden infisical aio runtime and tooling
- Tighten redis package version selection
- Correct qemu action pin

### Other Changes

- Initial commit
- Harden Infisical AIO template and container packaging
- Use `Reinforce Infisical AIO runtime and template checks`
- Improve build pipeline and README
- Merge branch 'main' into codex/initial-scaffold
- Merge branch 'main' into codex/audit-env-surface-and-validation

<!-- generated by git-cliff -->
